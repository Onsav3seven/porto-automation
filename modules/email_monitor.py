"""Monitoramento de e-mails: leitura IMAP, anexos e respostas.

Regras:
- credenciais no keyring (serviço "PortoAutomationsEmail")
- somente remetentes autorizados têm anexos baixados (opcional)
- anexos caem na pasta de entrada e passam pela rotina normal
  (deduplicação, validação e pendência de revisão)
- ENVIO de e-mail exige confirmação humana explícita — nunca automático
"""

from __future__ import annotations

import imaplib
import smtplib
from datetime import datetime
from email import message_from_bytes
from email.header import decode_header
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

import config
from database.db import Banco

SERVICO_SENHA = "PortoAutomationsEmail"
EXTENSOES_ANEXO = {".pdf", ".xml", ".xlsx", ".xls", ".png", ".jpg", ".jpeg",
                   ".csv", ".txt"}
CHAVE_SERVIDOR = "email_servidor"
CHAVE_PORTA = "email_porta"
CHAVE_USUARIO = "email_usuario"
CHAVE_AUTORIZADOS = "email_remetentes_autorizados"  # separados por vírgula


# ---------- configuração ----------


def configuracao(banco: Banco | None = None) -> dict:
    banco = banco or Banco()
    return {
        "servidor": banco.obter_config(CHAVE_SERVIDOR, "imap.gmail.com"),
        "porta": int(banco.obter_config(CHAVE_PORTA, "993") or 993),
        "usuario": banco.obter_config(CHAVE_USUARIO, ""),
        "autorizados": [r.strip().lower() for r in
                       banco.obter_config(CHAVE_AUTORIZADOS, "").split(",")
                       if r.strip()],
    }


def salvar_configuracao(banco: Banco, servidor: str, porta: int,
                        usuario: str, senha: str,
                        autorizados: str = "") -> None:
    banco.definir_config(CHAVE_SERVIDOR, servidor.strip())
    banco.definir_config(CHAVE_PORTA, str(porta))
    banco.definir_config(CHAVE_USUARIO, usuario.strip())
    banco.definir_config(CHAVE_AUTORIZADOS, autorizados.strip())
    if senha.strip():
        from ai import chaves  # mesmo cofre do Windows (keyring)
        import keyring
        keyring.set_password(SERVICO_SENHA, usuario.strip(), senha.strip())


def _senha(usuario: str) -> str:
    import keyring
    return keyring.get_password(SERVICO_SENHA, usuario) or ""


def _autorizado(de: str, permitidos: list[str]) -> bool:
    if not permitidos:
        return True
    _, endereco = parseaddr(de)
    return endereco.lower() in permitidos


# ---------- leitura ----------


def _texto(valor: str | None) -> str:
    if not valor:
        return ""
    partes = decode_header(valor)
    saida = []
    for trecho, codificacao in partes:
        if isinstance(trecho, bytes):
            saida.append(trecho.decode(codificacao or "utf-8", errors="replace"))
        else:
            saida.append(trecho)
    return "".join(saida)


def listar_mensagens(banco: Banco | None = None,
                     limite: int = 20) -> list[dict]:
    """Lista as mensagens não lidas (sem baixar nada)."""
    cfg = configuracao(banco)
    if not cfg["usuario"]:
        raise ValueError("E-mail não configurado — preencha a aba Monitoramento.")

    with imaplib.IMAP4_SSL(cfg["servidor"], cfg["porta"]) as imap:
        imap.login(cfg["usuario"], _senha(cfg["usuario"]))
        imap.select("INBOX")
        _, dados = imap.search(None, "UNSEEN")
        uids = dados[0].split()[-limite:][::-1]

        mensagens = []
        for uid in uids:
            _, conteudo = imap.fetch(uid, "(BODY.PEEK[HEADER])")
            cabecalho = message_from_bytes(conteudo[0][1])
            de = cabecalho.get("From", "")
            mensagens.append({
                "uid": uid.decode(),
                "de": _texto(de),
                "assunto": _texto(cabecalho.get("Subject", "")),
                "data": cabecalho.get("Date", ""),
                "autorizado": _autorizado(de, cfg["autorizados"]),
            })
    return mensagens


def baixar_anexos(pasta: Path | str | None = None,
                  banco: Banco | None = None,
                  limite: int = 30) -> dict:
    """Baixa anexos das mensagens não lidas para a pasta de entrada.

    Mensagens de remetentes não autorizados são ignoradas (quando a
    lista de autorizados está definida) e permanecem não lidas.
    Cada anexo é gravado e conferido (existência + tamanho) e registrado
    na auditoria ANTES de a mensagem ser marcada como lida; qualquer
    falha deixa a mensagem não lida para nova tentativa.
    """
    banco = banco or Banco()
    pasta = Path(pasta) if pasta else config.ENTRADA
    pasta.mkdir(parents=True, exist_ok=True)
    cfg = configuracao(banco)
    if not cfg["usuario"]:
        raise ValueError("E-mail não configurado — preencha a aba Monitoramento.")

    baixados: list[str] = []
    ignoradas: list[str] = []
    falhas: list[str] = []
    com_anexo = 0

    with imaplib.IMAP4_SSL(cfg["servidor"], cfg["porta"]) as imap:
        imap.login(cfg["usuario"], _senha(cfg["usuario"]))
        imap.select("INBOX")
        _, dados = imap.search(None, "UNSEEN")
        uids = dados[0].split()[:limite]

        for uid in uids:
            _, conteudo = imap.fetch(uid, "(BODY.PEEK[])")
            if not conteudo or conteudo[0] is None:
                continue
            msg = message_from_bytes(conteudo[0][1])
            de = msg.get("From", "")

            if not _autorizado(de, cfg["autorizados"]):
                ignoradas.append(_texto(de))
                continue

            anexos = [p for p in msg.walk()
                      if p.get_content_disposition() == "attachment"]
            if anexos:
                com_anexo += 1

            # Grava cada anexo e CONFERE (existe + tamanho bate) antes de
            # qualquer registro; a mensagem só é marcada como lida depois
            # de tudo conferido — se falhar, ela permanece não lida e a
            # próxima varredura tenta de novo.
            gravados: list[Path] = []
            falha = ""
            for anexo in anexos:
                nome = Path(_texto(anexo.get_filename() or "anexo")).name
                if Path(nome).suffix.lower() not in EXTENSOES_ANEXO:
                    continue
                corpo = anexo.get_payload(decode=True) or b""
                if not corpo:
                    banco.registrar_execucao(
                        "email", "anexo_vazio", "info",
                        f"uid {uid.decode()}: {nome} vazio — ignorado")
                    continue
                destino = pasta / f"email{uid.decode()}_{nome}"
                try:
                    destino.write_bytes(corpo)
                    if not destino.exists() or \
                            destino.stat().st_size != len(corpo):
                        falha = f"gravação incompleta: {destino.name}"
                        break
                    gravados.append(destino)
                except OSError as erro:
                    falha = f"{destino.name}: {erro}"
                    break

            if falha:
                # remove qualquer resto parcial: anexo incompleto não pode
                # cair na pasta de entrada como se fosse válido
                for parcial in pasta.glob(f"email{uid.decode()}_*"):
                    if parcial.name not in {g.name for g in gravados}:
                        try:
                            parcial.unlink(missing_ok=True)
                        except OSError:
                            pass
                falhas.append(f"uid {uid.decode()}: {falha}")
                banco.registrar_execucao(
                    "email", "anexo_falha", "erro",
                    f"uid {uid.decode()}: {falha} — mensagem mantida não lida")
                continue

            # Gravado e conferido → registra na auditoria e SÓ ENTÃO marca
            # a mensagem como processada (\Seen).
            for destino in gravados:
                banco.registrar_execucao("email", "anexo_gravado", "ok",
                                         destino.name)
                baixados.append(destino.name)
            imap.store(uid, "+FLAGS", "\\Seen")  # não reprocessa

    banco.registrar_execucao(
        "email", "baixar_anexos", "ok",
        f"{len(baixados)} anexo(s) de {com_anexo} mensagem(ns)"
        + (f", {len(ignoradas)} remetente(s) não autorizado(s)"
           if ignoradas else "")
        + (f", {len(falhas)} falha(s) — mensagens mantidas não lidas"
           if falhas else ""),
    )
    return {"baixados": baixados, "mensagens_com_anexo": com_anexo,
            "ignoradas": ignoradas, "falhas": falhas}


# ---------- respostas ----------

MODELO_RESPOSTA = """Prezado(a) {nome},

Recebemos sua mensagem "{assunto}" ({data}) e os documentos anexados
foram encaminhados para análise.

Retornamos com a confirmação em até 1 dia útil.

Atenciosamente,
{remetente}

--- MENSAGEM GERADA PELO PORTO AUTOMATIONS AI (rascunho) ---
Edite, revise e envie manualmente. Este programa NÃO envia e-mails
automaticamente sem confirmação humana.
"""


def preparar_resposta(mensagem: dict,
                      banco: Banco | None = None) -> Path:
    """Gera um rascunho de resposta em texto para revisão humana."""
    banco = banco or Banco()
    cfg = configuracao(banco)
    pasta = config.BASE_DIR / "respostas"
    pasta.mkdir(parents=True, exist_ok=True)

    nome = parseaddr(mensagem.get("de", ""))[0] or mensagem.get("de", "Senhor(a)")
    corpo = MODELO_RESPOSTA.format(
        nome=nome,
        assunto=mensagem.get("assunto", "(sem assunto)"),
        data=mensagem.get("data", ""),
        remetente=cfg["usuario"] or "(seu e-mail)",
    )
    seguro = "".join(c if c.isalnum() else "_" for c in
                     mensagem.get("assunto", "resposta"))[:40]
    caminho = pasta / f"resposta_{datetime.now():%Y%m%d_%H%M%S}_{seguro}.txt"
    caminho.write_text(corpo, encoding="utf-8")
    banco.registrar_execucao("email", "preparar_resposta", "ok",
                             caminho.name)
    return caminho


def enviar_resposta(destinatario: str, assunto: str, corpo: str,
                    banco: Banco | None = None,
                    confirmacao_humana: bool = False) -> None:
    """Envia e-mail SOMENTE com confirmação humana explícita."""
    if not confirmacao_humana:
        raise PermissionError(
            "Envio de e-mail exige confirmação humana (confirmacao_humana=True)."
        )
    banco = banco or Banco()
    cfg = configuracao(banco)
    if not cfg["usuario"]:
        raise ValueError("E-mail não configurado.")

    mensagem = EmailMessage()
    mensagem["From"] = cfg["usuario"]
    mensagem["To"] = destinatario
    mensagem["Subject"] = assunto
    mensagem.set_content(corpo)

    with smtplib.SMTP_SSL(cfg["servidor"], 465) as smtp:
        smtp.login(cfg["usuario"], _senha(cfg["usuario"]))
        smtp.send_message(mensagem)

    banco.registrar_execucao("email", "enviar_resposta", "ok",
                             f"para {destinatario}: {assunto}")
