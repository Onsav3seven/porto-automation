"""Apresentação em PowerPoint com telas REAIS do aplicativo.

O que faz:
  1. cria uma pasta de dados de demonstração descartável
     (PORTO_BASE_DIR) — os dados reais do usuário não são tocados;
  2. abre a interface e executa o fluxo: processar notas → gerar
     relatório → fotos reais (opcional, PORTO_FOTOS_REAIS) → histórico
     → montar fluxo → demais abas;
  3. captura a janela a cada etapa (janela em primeiro plano +
     captura de tela da área da janela);
  4. monta docs/Apresentacao-PortoAutomations-<versão>.pptx.

Uso:
    .venv\\Scripts\\python.exe scripts\\fazer_apresentacao.py [saida.pptx]
"""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import time
from ctypes import wintypes
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

# ----- dados de demonstração descartáveis (ANTES de importar config) -----
DEMO = Path(os.environ.get("PORTO_DEMO_DIR",
                            Path.home() / "PortoAutomations_demo"))
if DEMO.exists():
    shutil.rmtree(DEMO, ignore_errors=True)
os.environ["PORTO_BASE_DIR"] = str(DEMO)

TELAS_DIR = Path(os.environ.get("PORTO_TELAS_DIR",
                                Path.home() / "AppData/Local/Temp"
                                / "opencode" / "porto_apresentacao"))

# Fotos reais de cupom (opcional) — aponte PORTO_FOTOS_REAIS para outra
# pasta com .jpeg; se não existir, a demonstração pula essa etapa.
FOTOS = Path(os.environ.get("PORTO_FOTOS_REAIS",
                            Path.home() / "AppData/Local/Temp"
                            / "opencode" / "notas_reais"))

user32 = ctypes.windll.user32

# argtypes: sem isso o ctypes passa -1 (HWND_TOPMOST) errado em 64 bits
# e o SetWindowPos falha em silêncio — a janela nunca vai pra cima.
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL

AZUL = (0x1F, 0x4E, 0x78)
AZUL_ESC = (0x14, 0x33, 0x4F)
CLARO = (0xE8, 0xF0, 0xF8)


# ---------------------------------------------------------------- captura

def _janela_do_app() -> int | None:
    """HWND da janela visível deste processo com o título do app."""
    achados: list[int] = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND,
                                  wintypes.LPARAM)

    def cb(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid() and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            if "Porto Automations" in buf.value:
                achados.append(hwnd)
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return achados[0] if achados else None


def capturar(hwnd: int, caminho: Path) -> None:
    """Captura a janela do app na tela (janela em primeiro plano).

    PrintWindow não renderiza janelas Tk (testado: volta tudo preto),
    então usamos captura de tela da área da janela — com a janela
    ativada e o cursor afastado para sumir com tooltips/miniaturas.
    """
    from PIL import ImageGrab

    user32.SetForegroundWindow(hwnd)
    for _ in range(30):                         # espera ficar em primeiro
        if user32.GetForegroundWindow() == hwnd:
            break
        time.sleep(0.05)

    def _no_top(novo_pai: int) -> None:
        # NOSIZE|NOMOVE|NOACTIVATE — HWND_TOPMOST/-2 com argtypes certo
        user32.SetWindowPos(hwnd, novo_pai, 0, 0, 0, 0,
                            0x0001 | 0x0002 | 0x0010)

    img = None
    for tentativa in range(3):
        # HWND_TOPMOST: janela por cima de todas durante a captura, mesmo
        # que o usuário esteja com outra janela em uso.
        _no_top(-1)
        user32.SetCursorPos(2, 2)               # fora da barra de tarefas
        time.sleep(0.5)                         # deixa sumir sobreposições
        ret = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(ret))
        w, h = ret.right - ret.left, ret.bottom - ret.top
        if w <= 0 or h <= 0:
            raise RuntimeError("janela sem tamanho")
        img = ImageGrab.grab(bbox=(ret.left, ret.top, ret.right, ret.bottom),
                             all_screens=True)
        # sanidade: o app é escuro; captura clara = outra janela por cima
        media = img.convert("L").resize((1, 1)).getpixel((0, 0))
        if media < 150:
            break
        print(f"  ! captura clara (média {media}) — tentativa "
              f"{tentativa + 1}")
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    _no_top(-2)                                 # volta ao normal
    caminho.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(caminho)


# ------------------------------------------------------------- demo (app)

def rodar_demo() -> dict[str, Path]:
    """Abre o app, executa o fluxo e captura as telas. Retorna telas."""
    from scripts.gerar_notas_exemplo import gerar as gerar_notas
    from interface.app import App

    TELAS_DIR.mkdir(parents=True, exist_ok=True)
    for velha in TELAS_DIR.glob("*.png"):
        velha.unlink()

    criadas = gerar_notas(DEMO / "entrada")     # 10 XMLs de exemplo
    print(f"  {len(criadas)} documento(s) de exemplo na pasta de entrada")

    telas: dict[str, Path] = {}
    app = App()
    app.update_idletasks()

    def _trava_de_seguranca():                  # não deixa o app eterno
        try:
            app.destroy()
        except Exception:
            pass

    app.after(270_000, _trava_de_seguranca)

    def pegar(nome: str) -> None:
        hwnd = _janela_do_app()
        if not hwnd:
            print(f"  ! janela nao encontrada para {nome}")
            return
        destino = TELAS_DIR / f"{nome}.png"
        try:
            capturar(hwnd, destino)
            telas[nome] = destino
            print(f"  tela capturada: {destino.name}")
        except Exception as erro:               # nunca derruba a sequência
            print(f"  ! falha ao capturar {nome}: {erro}")

    tem_fotos = FOTOS.exists() and any(FOTOS.glob("*.jpeg"))

    def limpar_status() -> None:
        app.status.configure(text="")

    def esperar(pedido: str, entao, tentativas: int = 80) -> None:
        """Espera a mensagem final de uma ação aparecer no status."""
        resto = [tentativas]

        def checar() -> None:
            texto = str(app.status.cget("text"))
            if pedido in texto or "Nenhum documento" in texto \
                    or resto[0] <= 0:
                app.after(450, entao)
            else:
                resto[0] -= 1
                app.after(500, checar)

        checar()

    # -- sequência de demonstração ------------------------------------
    def p01():
        app.abas.set("Notas Fiscais")
        app.after(500, p02)

    def p02():
        pegar("01_notas")
        limpar_status()
        app._em_thread(app._processar_notas)       # clique em "Processar"
        esperar("processada", p03)

    def p03():
        pegar("02_processadas")
        app.abas.set("Relatórios")
        app.after(600, p04)

    def p04():
        limpar_status()
        app._em_thread(app._gerar_relatorio)       # clique em "Gerar relatório"
        esperar("Relatório gerado", p05)

    def p05():
        pegar("03_relatorios")
        if tem_fotos:                             # 2ª rodada: fotos reais
            for foto in sorted(FOTOS.glob("*.jpeg")):
                shutil.copy2(foto, DEMO / "entrada" / foto.name)
            app.abas.set("Notas Fiscais")
            app.after(500, p06)
        else:
            p07()

    def p06():
        limpar_status()
        app._em_thread(app._processar_notas)       # OCR demora mais
        esperar("processada", p07, tentativas=180)

    def p07():
        if tem_fotos:
            pegar("04_fotos")
        app.abas.set("Histórico")
        app.after(700, p08)

    def p08():
        app._atualizar_historico()
        app.after(450, p09)

    def p09():
        pegar("05_historico")
        app.abas.set("Fluxos")
        app.after(700, p10)

    def p10():
        from workflows import catalogo
        nomes = catalogo.nomes_amigaveis()
        app.fluxo_nome.insert(0, "Rotina diária de exemplo")
        for i in (0, 1, min(3, len(nomes) - 1)):
            app.combo_catalogo.set(nomes[i])
            app._adicionar_etapa()
        app._salvar_fluxo()
        app.after(700, p11)

    def p11():
        pegar("06_fluxos")
        app.abas.set("Agendamento")
        app.after(600, p12)

    def p12():
        pegar("07_agendamento")
        app.abas.set("Monitoramento")
        app.after(600, p13)

    def p13():
        pegar("08_monitoramento")
        app.abas.set("IA")
        app.after(600, p14)

    def p14():
        pegar("09_ia")
        app.destroy()

    app.after(1800, p01)
    app.mainloop()
    return telas


# --------------------------------------------------------------- pptx

def montar_pptx(telas: dict[str, Path], saida: Path) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    cor_azul = RGBColor(*AZUL)
    cor_azul_esc = RGBColor(*AZUL_ESC)
    cor_claro = RGBColor(*CLARO)
    branco = RGBColor(0xFF, 0xFF, 0xFF)
    texto = RGBColor(0x22, 0x22, 0x22)
    cinza = RGBColor(0x66, 0x66, 0x66)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    fundo = prs.slide_layouts[6]
    versao = __import__("config").APP_VERSAO

    def retangulo(slide, x, y, w, h, cor, sem_linha=True):
        forma = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
        forma.fill.solid()
        forma.fill.fore_color.rgb = cor
        if sem_linha:
            forma.line.fill.background()
        try:
            forma.shadow.inherit = False
        except Exception:
            pass
        return forma

    def caixa_texto(slide, x, y, w, h, ancor=None):
        tb = slide.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        if ancor is not None:
            tf.vertical_anchor = ancor
        return tf

    def par(tf, texto_, tam=14, cor=texto, negrito=False, primeiro=False,
            espaco=8, alinhamento=None, nome="Calibri"):
        p = tf.paragraphs[0] if primeiro else tf.add_paragraph()
        p.text = texto_
        p.font.size = Pt(tam)
        p.font.bold = negrito
        p.font.color.rgb = cor
        p.font.name = nome
        p.space_after = Pt(espaco)
        if alinhamento is not None:
            p.alignment = alinhamento
        return p

    def barra_titulo(slide, titulo: str, rodape: bool = True) -> None:
        retangulo(slide, 0, 0, prs.slide_width, Inches(1.0), cor_azul)
        tf = caixa_texto(slide, Inches(0.5), 0, Inches(12.3), Inches(1.0),
                         MSO_ANCHOR.MIDDLE)
        par(tf, titulo, tam=26, cor=branco, negrito=True, primeiro=True,
            espaco=0)
        if rodape:
            tf2 = caixa_texto(slide, Inches(8.5), Inches(7.02),
                              Inches(4.5), Inches(0.4))
            par(tf2, f"Porto Automations AI · v{versao} · "
                     f"{date.today().strftime('%d/%m/%Y')}",
                tam=10, cor=cinza, primeiro=True, espaco=0,
                alinhamento=PP_ALIGN.RIGHT)

    def bullets(slide, itens, x, y, w, h, tam=14, cor=texto):
        tf = caixa_texto(slide, x, y, w, h)
        for i, item in enumerate(itens):
            par(tf, f"•  {item}", tam=tam, cor=cor, primeiro=(i == 0),
                espaco=10)
        return tf

    # ---------------- 1. capa ----------------
    s = prs.slides.add_slide(fundo)
    retangulo(s, 0, 0, prs.slide_width, prs.slide_height, cor_azul)
    retangulo(s, 0, Inches(3.02), prs.slide_width, Inches(0.05), cor_claro)
    tf = caixa_texto(s, Inches(1.0), Inches(2.0), Inches(11.3), Inches(1.0))
    par(tf, "Porto Automations AI", tam=46, cor=branco, negrito=True,
        primeiro=True, espaco=0, alinhamento=PP_ALIGN.CENTER)
    tf = caixa_texto(s, Inches(1.0), Inches(3.25), Inches(11.3), Inches(1.4))
    par(tf, "Apresentação de produto — demonstração com telas reais "
            "do aplicativo", tam=20, cor=cor_claro, primeiro=True,
        espaco=6, alinhamento=PP_ALIGN.CENTER)
    par(tf, "Notas fiscais · Relatórios · E-mails · Agendamento · "
            "Fluxos · IA opcional", tam=15, cor=cor_claro,
        alinhamento=PP_ALIGN.CENTER)
    tf = caixa_texto(s, Inches(1.0), Inches(5.6), Inches(11.3), Inches(1.2))
    par(tf, f"Versão {versao}  ·  {date.today().strftime('%d/%m/%Y')}",
        tam=16, cor=branco, negrito=True, primeiro=True, espaco=4,
        alinhamento=PP_ALIGN.CENTER)
    par(tf, "Desenvolvido por Fernando Vidal Porto", tam=14,
        cor=cor_claro, alinhamento=PP_ALIGN.CENTER)

    # ---------------- 2. o que é ----------------
    s = prs.slides.add_slide(fundo)
    barra_titulo(s, "O que é o Porto Automations AI")
    bullets(s, [
        "Aplicativo de desktop para Windows que automatiza tarefas "
        "administrativas repetitivas",
        "Notas fiscais (XML, PDF e imagem via OCR) → planilha Excel "
        "consolidada",
        "Relatórios por emitente com indicadores e gráfico",
        "Organização automática de arquivos por tipo e mês",
        "Monitoramento de pasta e de e-mail (IMAP) com baixa de anexos",
        "Rotinas agendadas, fluxos personalizados e IA opcional",
    ], Inches(0.6), Inches(1.45), Inches(7.2), Inches(5.4), tam=16)
    painel = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                Inches(8.3), Inches(1.45),
                                Inches(4.5), Inches(5.3))
    painel.fill.solid()
    painel.fill.fore_color.rgb = cor_claro
    painel.line.color.rgb = cor_azul
    try:
        painel.shadow.inherit = False
    except Exception:
        pass
    tf = caixa_texto(s, Inches(8.65), Inches(1.7), Inches(3.9), Inches(4.9))
    par(tf, "Princípios do produto", tam=17, cor=cor_azul, negrito=True,
        primeiro=True, espaco=12)
    for item in ("Nada é lançado errado — inconsistências ficam pendentes",
                 "Nada sai sem gente no comando — envio exige confirmação "
                 "humana",
                 "Tudo fica registrado — aba Histórico (auditoria)",
                 "Seus dados ficam na sua máquina — sem servidor nem "
                 "assinatura"):
        par(tf, f"•  {item}", tam=14, cor=texto, espaco=12)

    # ---------------- 3. fluxo ----------------
    s = prs.slides.add_slide(fundo)
    barra_titulo(s, "Como funciona (fluxo diário)")
    passos = [
        ("1. Entrada", "E-mail (IMAP) ou pasta recebida — os anexos caem "
                       "sozinhos na pasta de entrada"),
        ("2. Leitura e validação", "XML, PDF e OCR; CNPJ, valor e "
                                   "assinatura digital conferidos"),
        ("3. Planilha + relatório", "Excel consolidado por emitente, com "
                                    "resumo e gráfico"),
        ("4. Auditoria", "Cada ação registrada na aba Histórico — "
                         "pendentes ficam na fila de revisão"),
    ]
    x = Inches(0.45)
    larg = Inches(2.85)
    for i, (titulo, desc) in enumerate(passos):
        caixa = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                   x, Inches(2.2), larg, Inches(2.3))
        caixa.fill.solid()
        caixa.fill.fore_color.rgb = cor_claro
        caixa.line.color.rgb = cor_azul
        try:
            caixa.shadow.inherit = False
        except Exception:
            pass
        tf = caixa.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.12)
        tf.margin_right = Inches(0.12)
        tf.margin_top = Inches(0.12)
        par(tf, titulo, tam=16, cor=cor_azul, negrito=True, primeiro=True,
            espaco=6, alinhamento=PP_ALIGN.CENTER)
        par(tf, desc, tam=12.5, cor=texto, alinhamento=PP_ALIGN.CENTER)
        if i < 3:
            tf_seta = caixa_texto(s, x + larg, Inches(2.9), Inches(0.55),
                                  Inches(0.8), MSO_ANCHOR.MIDDLE)
            par(tf_seta, "→", tam=30, cor=cor_azul, negrito=True,
                primeiro=True, espaco=0, alinhamento=PP_ALIGN.CENTER)
        x = x + larg + Inches(0.55)
    tf = caixa_texto(s, Inches(0.45), Inches(5.1), Inches(12.4),
                     Inches(1.6))
    par(tf, "Documento com dado inconsistente NUNCA é lançado: fica "
            "“pendente” com o motivo e só entra na planilha "
            "depois da correção (botão “Reprocessar pendentes”).",
        tam=16, cor=cor_azul_esc, negrito=True, primeiro=True, espaco=8,
        alinhamento=PP_ALIGN.CENTER)
    par(tf, "O uso de inteligência artificial é opcional e depende de "
            "autorização explícita da empresa com limite mensal de gastos.",
        tam=14, cor=cinza, alinhamento=PP_ALIGN.CENTER)

    # ---------------- telas ----------------
    cenas = [
        ("01_notas", "1 · Notas fiscais — tela inicial", [
            "“Selecionar pasta de entrada” e “Processar notas” em um clique",
            "Lê XML, PDF com texto e PDF/imagem escaneada (OCR em português)",
            "Deduplicação por hash: o mesmo arquivo nunca é lançado duas vezes",
            "IA como fallback nos pendentes — só com autorização (opt-in)",
        ]),
        ("02_processadas", "2 · Processamento — resultado real", [
            "10 documentos lidos e validados em segundos",
            "8 lançados como ok · 2 pendentes de revisão (CNPJ inválido e "
            "valor zerado)",
            "Pendentes nunca entram sozinhos — o motivo aparece na planilha",
            "“Reprocessar pendentes” libera nova tentativa após a correção",
        ]),
        ("03_relatorios", "3 · Relatórios — Excel para a contabilidade", [
            "“Gerar relatório” cria o resumo por emitente (CNPJ, nº de "
            "notas, total)",
            "Gráfico de barras e cabeçalho formatados",
            "“Executar rotina completa”: notas → relatório → arquivamento",
            "Pasta “relatorios” sempre com a versão mais recente",
        ]),
        ("04_fotos", "4 · Fotos reais → fila de revisão", [
            "7 cupons fotografados (WhatsApp) entraram na pasta de entrada",
            "OCR tentou ler o layout de cupom NFC-e (modelo 65) — fora do "
            "escopo NF-e 55",
            "Nada foi lançado: 6 sem campos reconhecidos + 1 incompleto = "
            "7 pendentes",
            "Corrigindo (ou com IA autorizada): “Reprocessar pendentes” "
            "reprocessa a fila",
        ]),
        ("05_historico", "5 · Histórico — trilha de auditoria", [
            "Cada ação vira uma linha: hora, status, módulo/ação e detalhe",
            "10 XMLs processados, relatório gerado e 7 fotos pendentes — "
            "tudo registrado",
            "Atualização em um clique — base para auditoria interna",
            "Backup = copiar o arquivo porto.db da pasta de dados",
        ]),
        ("06_fluxos", "6 · Fluxos — rotinas personalizadas", [
            "Monte rotinas próprias com o catálogo de etapas (até 30)",
            "Reordene com ↑ ↓, remova com × e marque etapas opcionais",
            "Salve no banco e execute agora ou agende",
            "Só etapas do catálogo rodam — nenhum código externo",
        ]),
        ("07_agendamento", "7 · Agendamento — roda sozinho", [
            "Rotinas em horário fixo (ex.: todo dia às 18:00)",
            "“Registrar no Agendador do Windows” → executa com o app "
            "fechado",
            "“Executar em 10 segundos” para testar na hora",
            "Ative e desative o agendamento com um botão",
        ]),
        ("08_monitoramento", "8 · Monitoramento — pasta e e-mail", [
            "Monitor de pasta: processa documentos novos a cada X minutos",
            "Monitor de e-mail (IMAP): baixa anexos de remetentes "
            "autorizados",
            "A senha do e-mail fica no cofre de credenciais do Windows",
            "O programa NUNCA envia e-mail sozinho — resposta exige "
            "confirmação humana",
        ]),
        ("09_ia", "9 · Inteligência artificial — opcional e controlada", [
            "Provedores OpenAI, Gemini ou Claude — uso 100% opcional",
            "Bloqueada por padrão: exige autorização explícita + limite "
            "mensal (padrão US$ 10)",
            "Chave no Credential Manager do Windows; resposta validada "
            "antes de virar planilha",
            "Custo real de tokens registrado em cada chamada no Histórico",
        ]),
    ]
    for arquivo, titulo, itens in cenas:
        caminho = telas.get(arquivo)
        if not caminho or not caminho.exists():
            continue
        s = prs.slides.add_slide(fundo)
        barra_titulo(s, titulo)
        moldura = retangulo(s, Inches(0.38), Inches(1.32), Inches(8.24),
                            Inches(5.56), branco, sem_linha=False)
        moldura.line.color.rgb = cor_azul
        moldura.line.width = Pt(1.5)
        s.shapes.add_picture(str(caminho), Inches(0.45), Inches(1.39),
                             width=Inches(8.1))
        bullets(s, itens, Inches(8.85), Inches(1.5), Inches(4.15),
                Inches(5.3), tam=14)

    # ---------------- 9. segurança e limites ----------------
    s = prs.slides.add_slide(fundo)
    barra_titulo(s, "Segurança, requisitos e limites (v1.2.0)")
    bullets(s, [
        "Dados fiscais não saem da sua máquina — exceto o que você "
        "envia explicitamente à IA",
        "Assinatura do XML conferida localmente (digest + RSA) e CNPJ "
        "com dígito verificador",
        "Credenciais (chave de IA e senha de e-mail) só no cofre de "
        "senhas do Windows",
        "Instalação por usuário, sem servidor próprio e sem assinatura "
        "obrigatória",
    ], Inches(0.6), Inches(1.5), Inches(6.1), Inches(5.2), tam=15.5)
    bullets(s, [
        "Requisitos: Windows 10/11 64 bits; Tesseract OCR opcional "
        "para escaneados",
        "Limites: NF-e modelo 55; verificação de assinatura local "
        "(sem cadeia/revogação SEFAZ); fluxos até 30 etapas",
        "Backup: copiar a pasta %USERPROFILE%\\PortoAutomations "
        "(planilhas, relatórios e banco)",
        "Desinstalar o programa não apaga os seus dados",
    ], Inches(6.9), Inches(1.5), Inches(6.0), Inches(5.2), tam=15.5)

    # ---------------- 10. próximos passos ----------------
    s = prs.slides.add_slide(fundo)
    retangulo(s, 0, 0, prs.slide_width, prs.slide_height, cor_azul)
    tf = caixa_texto(s, Inches(1.0), Inches(0.9), Inches(11.3),
                     Inches(1.0))
    par(tf, "Próximos passos", tam=38, cor=branco, negrito=True,
        primeiro=True, espaco=0, alinhamento=PP_ALIGN.CENTER)
    tf = caixa_texto(s, Inches(1.6), Inches(2.3), Inches(10.1), Inches(4.2))
    for i, item in enumerate([
        "Instalar: PortoAutomations-Setup-1.2.0.exe — em minutos, sem "
        "administrador (dados preservados nas atualizações)",
        "Configurar: monitor de e-mail + rotina diária às 18:00 "
        "registrada no Agendador de Tarefas do Windows",
        "Manual do usuário em PDF (8 páginas) entregue junto com o "
        "instalador",
        "Repositório: github.com/portokami-boop/PortoAutomations",
    ]):
        par(tf, f"•  {item}", tam=18, cor=branco, primeiro=(i == 0),
            espaco=16, alinhamento=PP_ALIGN.LEFT)
    tf = caixa_texto(s, Inches(1.0), Inches(6.1), Inches(11.3),
                     Inches(1.0))
    par(tf, "Contato: Fernando Vidal Porto — Porto Automations AI "
            f"v{versao}", tam=16, cor=cor_claro, negrito=True,
        primeiro=True, espaco=0, alinhamento=PP_ALIGN.CENTER)

    saida.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(saida))
    return saida


# ---------------------------------------------------------------- main

def main() -> None:
    if len(sys.argv) > 1:
        saida = Path(sys.argv[1])
    else:
        import config
        saida = (RAIZ / "docs" /
                 f"Apresentacao-PortoAutomations-{config.APP_VERSAO}.pptx")

    print("1/3 abrindo o aplicativo e capturando as telas…")
    try:
        telas = rodar_demo()
    finally:
        shutil.rmtree(DEMO, ignore_errors=True)   # descarta dados demo

    print(f"2/3 {len(telas)} tela(s) capturada(s); montando o PowerPoint…")
    caminho = montar_pptx(telas, saida)
    print(f"3/3 apresentação gerada: {caminho} "
          f"({caminho.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
