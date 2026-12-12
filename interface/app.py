"""Interface gráfica do Porto Automations AI (CustomTkinter)."""

from __future__ import annotations

import threading
import traceback
from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog

import config
from ai import chaves
from ai.provedores import ADAPTADORES, MODELOS, criar_adaptador
from database.db import Banco
from modules import arquivos, notas_fiscais, planilhas, relatorios
from scheduler.agendador import Agendador
from workflows.rotinas import executar_rotina_notas

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

LOG_MODELO = "{hora}  [{status}]  {mensagem}"


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        config.garantir_pastas()
        self.banco = Banco()
        self.agendador = Agendador(self.banco)
        self.agendador.carregar_do_banco()
        self._agendamento_ativo = False

        self.title("Porto Automations AI")
        self.geometry("960x640")
        self.minsize(860, 560)

        self._montar_cabecalho()
        self._montar_abas()
        self._montar_rodape()
        self._carregar_config_ia()
        self._iniciar_agendamento_se_houver()

        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self.log("Sistema pronto para iniciar")

    # ---------- layout ----------

    def _montar_cabecalho(self) -> None:
        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.pack(fill="x", padx=20, pady=(18, 6))
        ctk.CTkLabel(topo, text="Porto Automations AI",
                     font=("Arial", 26, "bold")).pack(side="left")
        ctk.CTkLabel(topo, text=f"v{config.APP_VERSAO}",
                     text_color="gray").pack(side="right", pady=10)

    def _montar_abas(self) -> None:
        self.abas = ctk.CTkTabview(self, segmented_button_fg_color="#1F4E78")
        self.abas.pack(fill="both", expand=True, padx=20, pady=6)
        for nome in ("Notas Fiscais", "Relatórios", "Arquivos",
                     "Fluxos", "Agendamento", "Monitoramento", "IA",
                     "Histórico"):
            self.abas.add(nome)

        self._aba_notas()
        self._aba_relatorios()
        self._aba_arquivos()
        self._aba_fluxos()
        self._aba_agendamento()
        self._aba_monitoramento()
        self._aba_ia()
        self._aba_historico()

    def _montar_rodape(self) -> None:
        rodape = ctk.CTkFrame(self, fg_color="transparent")
        rodape.pack(fill="x", padx=20, pady=(4, 12))
        self.status = ctk.CTkLabel(rodape, text="Sistema pronto para iniciar",
                                   anchor="w")
        self.status.pack(fill="x")
        self.log_box = ctk.CTkTextbox(rodape, height=96, font=("Consolas", 12))
        self.log_box.pack(fill="x", pady=(6, 0))
        self.log_box.configure(state="disabled")

    # ---------- abas ----------

    def _aba_notas(self) -> None:
        aba = self.abas.tab("Notas Fiscais")
        ctk.CTkLabel(aba, text="Processa XMLs, PDFs e imagens (OCR): extrai "
                               "dados, evita duplicatas e gera a planilha "
                               "consolidada.",
                     wraplength=760, justify="left").pack(anchor="w", padx=12,
                                                          pady=(12, 8))
        linha = ctk.CTkFrame(aba, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=6)
        ctk.CTkButton(linha, text="Selecionar pasta de entrada",
                      command=self._selecionar_pasta).pack(side="left", padx=(0, 8))
        ctk.CTkButton(linha, text="Processar notas",
                      command=lambda: self._em_thread(self._processar_notas)
                      ).pack(side="left")
        ctk.CTkButton(
            linha, text="Reprocessar pendentes",
            fg_color="#8A6D1F", hover_color="#6E5718",
            command=lambda: self._em_thread(self._reprocessar_pendentes)
        ).pack(side="left", padx=8)
        ctk.CTkButton(linha, text="Pasta padrão",
                      command=lambda: self._log_e_status(
                          f"Entrada: {config.ENTRADA}")).pack(side="left", padx=8)
        self.usar_ia = ctk.CTkCheckBox(
            aba, text="Usar IA como fallback nos documentos pendentes")
        self.usar_ia.pack(anchor="w", padx=12, pady=(4, 0))
        self.pasta_atual = ctk.CTkLabel(aba, text=f"Pasta: {config.ENTRADA}",
                                        text_color="gray")
        self.pasta_atual.pack(anchor="w", padx=12)

    def _aba_relatorios(self) -> None:
        aba = self.abas.tab("Relatórios")
        ctk.CTkLabel(aba, text="Gera Excel com resumo por emitente, indicadores "
                               "e gráfico.",
                     wraplength=760, justify="left").pack(anchor="w", padx=12,
                                                          pady=(12, 8))
        linha = ctk.CTkFrame(aba, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=6)
        ctk.CTkButton(linha, text="Gerar relatório",
                      command=lambda: self._em_thread(self._gerar_relatorio)
                      ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(linha, text="Abrir pasta de relatórios",
                      command=self._abrir_relatorios).pack(side="left")
        ctk.CTkButton(linha, text="Executar rotina completa",
                      command=lambda: self._em_thread(self._rotina_completa)
                      ).pack(side="left", padx=8)

    def _aba_arquivos(self) -> None:
        aba = self.abas.tab("Arquivos")
        ctk.CTkLabel(aba, text="Classifica documentos em pastas por tipo "
                               "(pdf, xml, planilhas, imagens) e mês.",
                     wraplength=760, justify="left").pack(anchor="w", padx=12,
                                                          pady=(12, 8))
        ctk.CTkButton(aba, text="Organizar pasta de entrada",
                      command=lambda: self._em_thread(self._organizar_arquivos)
                      ).pack(anchor="w", padx=12, pady=6)

    def _aba_fluxos(self) -> None:
        from workflows import catalogo

        aba = self.abas.tab("Fluxos")
        ctk.CTkLabel(
            aba,
            text="Monte rotinas próprias juntando etapas prontas do catálogo. "
                 "O fluxo é salvo no banco e pode executar agora ou ser "
                 "agendado na aba Agendamento.",
            wraplength=760, justify="left").pack(anchor="w", padx=12,
                                                 pady=(12, 6))

        linha = ctk.CTkFrame(aba, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(linha, text="Nome do fluxo:").pack(side="left")
        self.fluxo_nome = ctk.CTkEntry(linha, width=240)
        self.fluxo_nome.pack(side="left", padx=6)
        ctk.CTkButton(linha, text="Salvar fluxo",
                      command=self._salvar_fluxo).pack(side="left", padx=4)
        ctk.CTkButton(
            linha, text="Executar agora",
            command=lambda: self._em_thread(self._executar_fluxo_ui)
        ).pack(side="left", padx=4)

        corpo = ctk.CTkFrame(aba, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=12, pady=6)

        esq = ctk.CTkFrame(corpo)
        esq.pack(side="left", fill="both", expand=True)
        ctk.CTkLabel(esq, text="Etapas do fluxo (ordem de execução):",
                     font=("Arial", 13, "bold")).pack(anchor="w", padx=8,
                                                      pady=(6, 2))
        self.lista_etapas = ctk.CTkScrollableFrame(esq, height=190)
        self.lista_etapas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.etapas_atuais: list[str] = []
        self._atualizar_lista_etapas()

        dir_ = ctk.CTkFrame(corpo)
        dir_.pack(side="left", fill="y", padx=(10, 0))
        ctk.CTkLabel(dir_, text="Catálogo de etapas:",
                     font=("Arial", 13, "bold")).pack(anchor="w", padx=8,
                                                      pady=(6, 2))
        self.combo_catalogo = ctk.CTkComboBox(
            dir_, values=catalogo.nomes_amigaveis(), width=300,
            command=self._passo_selecionado)
        self.combo_catalogo.set(catalogo.nomes_amigaveis()[0])
        self.combo_catalogo.pack(padx=8, pady=4)
        ctk.CTkButton(dir_, text="Adicionar etapa →",
                      command=self._adicionar_etapa).pack(padx=8, pady=4)
        self.desc_passo = ctk.CTkLabel(dir_, text="", wraplength=290,
                                       justify="left", text_color="gray")
        self.desc_passo.pack(padx=8, pady=(2, 8))
        self._passo_selecionado(catalogo.nomes_amigaveis()[0])

        linha2 = ctk.CTkFrame(aba, fg_color="transparent")
        linha2.pack(fill="x", padx=12, pady=(2, 6))
        ctk.CTkLabel(linha2, text="Fluxos salvos:").pack(side="left")
        self.combo_fluxos = ctk.CTkComboBox(
            linha2, values=["—"], width=240, state="readonly",
            command=self._fluxo_selecionado)
        self.combo_fluxos.set("—")
        self.combo_fluxos.pack(side="left", padx=6)
        ctk.CTkButton(linha2, text="Carregar",
                      command=self._carregar_fluxo_ui).pack(side="left",
                                                            padx=4)
        ctk.CTkButton(linha2, text="Excluir", fg_color="#8B2E2E",
                      hover_color="#6E2323",
                      command=self._excluir_fluxo_ui).pack(side="left",
                                                           padx=4)
        self._atualizar_combo_fluxos()

    # ---------- fluxos: etapas na tela ----------

    def _atualizar_lista_etapas(self) -> None:
        from workflows import catalogo
        for filho in self.lista_etapas.winfo_children():
            filho.destroy()
        if not self.etapas_atuais:
            ctk.CTkLabel(self.lista_etapas, text="Nenhuma etapa — adicione "
                         "do catálogo ao lado.", text_color="gray"
                         ).pack(anchor="w", padx=4, pady=6)
            return
        for i, id_passo in enumerate(self.etapas_atuais):
            passo = catalogo.CATALOGO[id_passo]
            row = ctk.CTkFrame(self.lista_etapas, fg_color="transparent")
            row.pack(fill="x", pady=2)
            marca = "" if passo.critica else "  (opcional)"
            ctk.CTkLabel(row, text=f"{i + 1}. {passo.nome}{marca}",
                         anchor="w").pack(side="left", fill="x",
                                          expand=True)
            ctk.CTkButton(row, text="↑", width=28,
                          command=lambda i=i: self._mover_etapa(i, -1)
                          ).pack(side="left", padx=1)
            ctk.CTkButton(row, text="↓", width=28,
                          command=lambda i=i: self._mover_etapa(i, 1)
                          ).pack(side="left", padx=1)
            ctk.CTkButton(row, text="✕", width=28, fg_color="#8B2E2E",
                          hover_color="#6E2323",
                          command=lambda i=i: self._remover_etapa(i)
                          ).pack(side="left", padx=1)

    def _passo_selecionado(self, nome: str) -> None:
        from workflows import catalogo
        passo = catalogo.por_nome_amigavel(nome)
        if passo:
            texto = passo.descricao
            if not passo.critica:
                texto += " [não crítico: falha não interrompe o fluxo]"
            self.desc_passo.configure(text=texto)

    def _adicionar_etapa(self) -> None:
        from workflows import catalogo
        passo = catalogo.por_nome_amigavel(self.combo_catalogo.get())
        if passo is None:
            return
        if len(self.etapas_atuais) >= 30:
            self.log("Máximo de 30 etapas por fluxo.")
            return
        self.etapas_atuais.append(passo.id)
        self._atualizar_lista_etapas()

    def _mover_etapa(self, indice: int, delta: int) -> None:
        alvo = indice + delta
        if not 0 <= alvo < len(self.etapas_atuais):
            return
        etapas = self.etapas_atuais
        etapas[indice], etapas[alvo] = etapas[alvo], etapas[indice]
        self._atualizar_lista_etapas()

    def _remover_etapa(self, indice: int) -> None:
        self.etapas_atuais.pop(indice)
        self._atualizar_lista_etapas()

    # ---------- fluxos: persistência ----------

    def _atualizar_combo_fluxos(self) -> None:
        nomes = [f["nome"] for f in self.banco.listar_fluxos()]
        valores = nomes or ["—"]
        atual = self.combo_fluxos.get()
        self.combo_fluxos.configure(values=valores)
        self.combo_fluxos.set(atual if atual in valores else valores[0])

    def _fluxo_selecionado(self, nome: str) -> None:
        if nome and nome != "—":
            self.fluxo_nome.delete(0, "end")
            self.fluxo_nome.insert(0, nome)
            self._carregar_etapas_do_fluxo(nome)

    def _carregar_etapas_do_fluxo(self, nome: str) -> None:
        from workflows.catalogo import CATALOGO
        registro = self.banco.obter_fluxo(nome)
        if registro is None:
            return
        # etapas cujo código não existe mais são descartadas na leitura
        self.etapas_atuais = [e for e in registro["etapas"] if e in CATALOGO]
        self._atualizar_lista_etapas()

    def _salvar_fluxo(self) -> None:
        from workflows import editor
        try:
            nome = editor.salvar_fluxo(self.banco, self.fluxo_nome.get(),
                                       list(self.etapas_atuais))
        except editor.ErroDeFluxo as erro:
            self.log(f"Não salvei o fluxo: {erro}")
            return
        self.log(f"Fluxo \"{nome}\" salvo com "
                 f"{len(self.etapas_atuais)} etapa(s).")
        self._atualizar_combo_fluxos()
        self._atualizar_rotinas_disponiveis()

    def _executar_fluxo_ui(self) -> None:
        from workflows import editor
        nome = (self.fluxo_nome.get() or "").strip()
        if not nome:
            self.log("Informe (ou carregue) o nome do fluxo para executar.")
            return
        try:
            resultado = editor.executar_fluxo(self.banco, nome)
        except editor.ErroDeFluxo as erro:
            self.log(f"Não executei o fluxo: {erro}")
            return
        resumo = ", ".join(f"{e['nome']}={e['status']}"
                           for e in resultado.get("etapas", []))
        self.log(f"Fluxo {nome}: {resultado.get('status')} — {resumo}")

    def _carregar_fluxo_ui(self) -> None:
        nome = self.combo_fluxos.get()
        if not nome or nome == "—":
            self.log("Nenhum fluxo salvo selecionado.")
            return
        self.fluxo_nome.delete(0, "end")
        self.fluxo_nome.insert(0, nome)
        self._carregar_etapas_do_fluxo(nome)
        self.log(f"Fluxo \"{nome}\" carregado para edição.")

    def _excluir_fluxo_ui(self) -> None:
        from workflows import editor
        nome = self.combo_fluxos.get()
        if not nome or nome == "—":
            self.log("Nenhum fluxo salvo selecionado.")
            return
        try:
            editor.remover_fluxo(self.banco, nome)
        except editor.ErroDeFluxo as erro:
            self.log(str(erro))
            return
        self.log(f"Fluxo \"{nome}\" removido.")
        if self.fluxo_nome.get().strip() == nome:
            self.fluxo_nome.delete(0, "end")
            self.etapas_atuais = []
            self._atualizar_lista_etapas()
        self._atualizar_combo_fluxos()
        self._atualizar_rotinas_disponiveis()

    def _aba_agendamento(self) -> None:
        from workflows.rotinas import ROTINAS, nome_amigavel

        aba = self.abas.tab("Agendamento")
        ctk.CTkLabel(
            aba,
            text="Execute rotinas em horários fixos. Enquanto o app estiver "
                 "aberto roda em segundo plano; para rodar com a janela "
                 "fechada, registre a tarefa no Agendador de Tarefas do Windows.",
            wraplength=760, justify="left").pack(anchor="w", padx=12, pady=(12, 8))

        linha = ctk.CTkFrame(aba, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(linha, text="Rotina:").pack(side="left")
        # rotinas de monitoramento têm aba própria (Monitoramento)
        self._atualizar_rotinas_disponiveis()
        self.combo_rotina = ctk.CTkComboBox(
            linha, values=list(self.rotinas_disponiveis), width=330)
        self.combo_rotina.set(list(self.rotinas_disponiveis)[0])
        self.combo_rotina.pack(side="left", padx=6)

        ctk.CTkLabel(linha, text="Hora:").pack(side="left", padx=(8, 2))
        self.hora_entry = ctk.CTkEntry(linha, width=48)
        self.hora_entry.insert(0, "18")
        self.hora_entry.pack(side="left")
        ctk.CTkLabel(linha, text="Min:").pack(side="left", padx=(6, 2))
        self.minuto_entry = ctk.CTkEntry(linha, width=48)
        self.minuto_entry.insert(0, "00")
        self.minuto_entry.pack(side="left")
        ctk.CTkButton(linha, text="Agendar", width=90,
                      command=self._adicionar_agendamento
                      ).pack(side="left", padx=8)

        linha2 = ctk.CTkFrame(aba, fg_color="transparent")
        linha2.pack(fill="x", padx=12, pady=4)
        self.lista_jobs = ctk.CTkTextbox(linha2, height=110,
                                         font=("Consolas", 12))
        self.lista_jobs.pack(side="left", fill="both", expand=True)
        lateral = ctk.CTkFrame(linha2, fg_color="transparent")
        lateral.pack(side="left", padx=(8, 0))
        self.combo_jobs = ctk.CTkComboBox(lateral, values=["—"], width=230,
                                          state="readonly")
        self.combo_jobs.pack(pady=(0, 6))
        ctk.CTkButton(lateral, text="Remover agendamento",
                      fg_color="#8B2E2E", hover_color="#6E2323",
                      command=self._remover_agendamento).pack(pady=(0, 6))
        self.btn_agendar = ctk.CTkButton(
            lateral, text="Ativar agendamento",
            command=self._alternar_agendamento)
        self.btn_agendar.pack(pady=(0, 6))
        ctk.CTkButton(lateral, text="Executar em 10 segundos",
                      command=self._executar_em_breve).pack()

        linha3 = ctk.CTkFrame(aba, fg_color="transparent")
        linha3.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(linha3, text="Com o Windows fechado:").pack(side="left")
        ctk.CTkButton(linha3, text="Registrar no Agendador do Windows",
                      command=self._registrar_tarefa_windows
                      ).pack(side="left", padx=8)
        ctk.CTkButton(linha3, text="Executar tarefa agora",
                      command=self._executar_tarefa_agora).pack(side="left")
        ctk.CTkButton(linha3, text="Remover tarefa",
                      fg_color="#8B2E2E", hover_color="#6E2323",
                      command=self._remover_tarefa_windows).pack(side="left",
                                                                padx=8)
        self.status_tarefa = ctk.CTkLabel(aba, text="", text_color="gray",
                                          anchor="w")
        self.status_tarefa.pack(fill="x", padx=12)
        self._atualizar_jobs()
        self._atualizar_status_tarefa()

    def _atualizar_rotinas_disponiveis(self) -> None:
        """Rebuild o combobox de rotinas: fixas + fluxos personalizados."""
        from workflows import editor as editor_fluxos
        from workflows.rotinas import ROTINAS, nome_amigavel

        self.rotinas_disponiveis = {
            nome_amigavel(k): k for k in ROTINAS
            if not k.startswith("monitor_")
        }
        self.rotinas_disponiveis.update(
            editor_fluxos.listar_para_agendamento(self.banco))
        if hasattr(self, "combo_rotina"):
            atual = self.combo_rotina.get()
            self.combo_rotina.configure(
                values=list(self.rotinas_disponiveis))
            if atual in self.rotinas_disponiveis:
                self.combo_rotina.set(atual)

    def _iniciar_agendamento_se_houver(self) -> None:
        """Liga o agendador sozinho se já existem rotinas salvas."""
        if self.agendador.listar_jobs():
            self.agendador.iniciar()
            self._agendamento_ativo = True
            self.btn_agendar.configure(text="Desativar agendamento")
            self.log("Agendamento carregado do banco de dados")
            self._atualizar_jobs()
            self._atualizar_status_monitores()

    def _adicionar_agendamento(self) -> None:
        rotina = self.rotinas_disponiveis.get(self.combo_rotina.get())
        if not rotina:
            return
        try:
            hora = int(self.hora_entry.get())
            minuto = int(self.minuto_entry.get())
            self.agendador.adicionar_diario(rotina, hora, minuto)
        except (ValueError, KeyError) as erro:
            self.log(f"Não foi possível agendar: {erro}")
            return
        if not self._agendamento_ativo:
            self.agendador.iniciar()
            self._agendamento_ativo = True
            self.btn_agendar.configure(text="Desativar agendamento")
        self.log(f"{rotina} agendado às {hora:02d}:{minuto:02d}")
        self._atualizar_jobs()

    def _remover_agendamento(self) -> None:
        rotina = self.combo_jobs.get()
        if not rotina or rotina == "—":
            return
        self.agendador.remover(rotina)
        self.log(f"Agendamento removido: {rotina}")
        self._atualizar_jobs()

    def _executar_em_breve(self) -> None:
        rotina = self.combo_jobs.get()
        if not rotina or rotina == "—":
            rotina = self.rotinas_disponiveis.get(self.combo_rotina.get())
        if not rotina:
            return
        if not self._agendamento_ativo:
            self.agendador.iniciar()
            self._agendamento_ativo = True
            self.btn_agendar.configure(text="Desativar agendamento")
        self.agendador.agendar_apos(10, rotina)
        self.log(f"{rotina} executará em 10 segundos")

    def _registrar_tarefa_windows(self) -> None:
        from scheduler import tarefa_windows
        try:
            hora = int(self.hora_entry.get())
            minuto = int(self.minuto_entry.get())
        except ValueError:
            self.log("Informe hora e minuto válidos para a tarefa do Windows.")
            return
        ok, saida = tarefa_windows.registrar(hora, minuto)
        self.log(("Tarefa do Windows criada" if ok else "Falha: ") + saida)
        self._atualizar_status_tarefa()

    def _remover_tarefa_windows(self) -> None:
        from scheduler import tarefa_windows
        ok, saida = tarefa_windows.desregistrar()
        self.log(("Tarefa do Windows removida" if ok else "Falha: ") + saida)
        self._atualizar_status_tarefa()

    def _executar_tarefa_agora(self) -> None:
        from scheduler import tarefa_windows
        ok, saida = tarefa_windows.executar_agora()
        self.log(("Tarefa disparada" if ok else "Falha: ") + saida)

    def _atualizar_status_tarefa(self) -> None:
        from scheduler import tarefa_windows
        info = tarefa_windows.situacao()
        if info["existe"]:
            texto = (f"Tarefa do Windows: {'ativa' if info['ativa'] else 'desativada'}"
                     + (f" · próxima execução: {info['proxima']}"
                        if info["proxima"] else ""))
            cor = "#7FD77F" if info["ativa"] else "#E0A030"
        else:
            texto = "Tarefa do Windows: não registrada"
            cor = "gray"
        self.status_tarefa.configure(text=texto, text_color=cor)

    def _alternar_agendamento(self) -> None:
        if self._agendamento_ativo:
            self.agendador.parar()
            self._agendamento_ativo = False
            self.btn_agendar.configure(text="Ativar agendamento")
            self.log("Agendamento desativado")
        else:
            self.agendador.iniciar()
            self._agendamento_ativo = True
            self.btn_agendar.configure(text="Desativar agendamento")
            self.log("Agendamento ativado")
        self._atualizar_jobs()

    def _atualizar_jobs(self) -> None:
        from workflows.rotinas import nome_amigavel
        jobs = self.agendador.listar_jobs()
        self.lista_jobs.configure(state="normal")
        self.lista_jobs.delete("1.0", "end")
        if not jobs:
            self.lista_jobs.insert(
                "end", "Nenhuma rotina agendada — escolha uma rotina, horário "
                       "e clique em \"Agendar\".\n")
        for job in jobs:
            nome = nome_amigavel(job["id"])
            self.lista_jobs.insert(
                "end", f"{job['id']:<26} {nome:<42} próxima: {job['proxima']}\n")
        self.lista_jobs.configure(state="disabled")
        self.combo_jobs.configure(values=[j["id"] for j in jobs] or ["—"])
        if jobs and self.combo_jobs.get() not in [j["id"] for j in jobs]:
            self.combo_jobs.set(jobs[0]["id"])

    def _aba_ia(self) -> None:
        aba = self.abas.tab("IA")
        grade = ctk.CTkFrame(aba, fg_color="transparent")
        grade.pack(fill="x", padx=12, pady=12)

        ctk.CTkLabel(grade, text="Provedor:").grid(row=0, column=0, sticky="w")
        self.provedor = ctk.CTkComboBox(grade, values=list(ADAPTADORES),
                                        command=self._provedor_mudou, width=160)
        self.provedor.set("OpenAI")
        self.provedor.grid(row=0, column=1, padx=8, pady=4)

        ctk.CTkLabel(grade, text="Modelo:").grid(row=1, column=0, sticky="w")
        self.modelo = ctk.CTkComboBox(grade, values=MODELOS["OpenAI"], width=220)
        self.modelo.set(MODELOS["OpenAI"][0])
        self.modelo.grid(row=1, column=1, padx=8, pady=4, sticky="w")

        ctk.CTkLabel(grade, text="Chave de API:").grid(row=2, column=0, sticky="w")
        self.chave_entry = ctk.CTkEntry(grade, width=320, show="•")
        self.chave_entry.grid(row=2, column=1, padx=8, pady=4, sticky="w")

        ctk.CTkLabel(grade, text="Limite de gastos (US$/mês):").grid(row=3,
                                                                    column=0,
                                                                    sticky="w")
        self.limite_entry = ctk.CTkEntry(grade, width=100)
        self.limite_entry.insert(0, "10")
        self.limite_entry.grid(row=3, column=1, padx=8, pady=4, sticky="w")

        self.autoriza_ia = ctk.CTkCheckBox(
            grade, text="Autorizo o envio de documentos à IA (obrigatório)",
            command=self._alternar_autorizacao)
        self.autoriza_ia.grid(row=4, column=1, sticky="w", pady=(4, 0))

        acoes = ctk.CTkFrame(grade, fg_color="transparent")
        acoes.grid(row=5, column=1, sticky="w", pady=8)
        ctk.CTkButton(acoes, text="Salvar chave no cofre do Windows",
                      command=self._salvar_chave).pack(side="left", padx=(0, 8))
        ctk.CTkButton(acoes, text="Testar conexão",
                      command=lambda: self._em_thread(self._testar_ia)
                      ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(acoes, text="Analisar documento com IA…",
                      command=lambda: self._em_thread(self._analisar_documento_ia)
                      ).pack(side="left")

        self.situacao_ia = ctk.CTkLabel(grade, text="", text_color="gray")
        self.situacao_ia.grid(row=6, column=1, sticky="w", pady=(2, 0))

        nota = ("A chave fica no Credential Manager do Windows (keyring), "
                "nunca no código nem no GitHub. Documentos confidenciais só "
                "são enviados à IA mediante autorização da empresa.")
        ctk.CTkLabel(aba, text=nota, wraplength=760, justify="left",
                     text_color="gray").pack(anchor="w", padx=12, pady=(4, 0))

        self.aba_ia_status = ctk.CTkLabel(aba, text="", text_color="#7FD77F")
        self.aba_ia_status.pack(anchor="w", padx=12)

    def _aba_historico(self) -> None:
        aba = self.abas.tab("Histórico")
        ctk.CTkButton(aba, text="Atualizar histórico",
                      command=self._atualizar_historico).pack(anchor="w",
                                                              padx=12, pady=8)
        self.historico = ctk.CTkTextbox(aba, font=("Consolas", 12))
        self.historico.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._atualizar_historico()

    # ---------- ações ----------

    def _selecionar_pasta(self) -> None:
        pasta = filedialog.askdirectory(title="Selecionar pasta de entrada")
        if pasta:
            self.pasta_atual.configure(text=f"Pasta: {pasta}")
            self.pasta_selecionada = Path(pasta)
            self.log(f"Pasta de entrada: {pasta}")

    def _processar_notas(self) -> None:
        pasta = getattr(self, "pasta_selecionada", config.ENTRADA)
        destino = config.BASE_DIR / "notas_consolidadas.xlsx"
        provedor_ia = None
        if self.usar_ia.get():
            provedor_ia = self.provedor.get()
        df = notas_fiscais.processar_notas(pasta, destino, self.banco,
                                           provedor_ia=provedor_ia)
        if df.empty:
            self.log("Nenhum documento novo para processar.")
            return
        status = df["Status"].astype(str)
        com_ia = int(status.str.startswith("ok (IA").sum())
        pendentes = int(status.str.startswith("pendente").sum())
        texto = f"{len(df)} nota(s) processada(s) → {destino.name}"
        if com_ia:
            texto += f" · {com_ia} via IA"
        if pendentes:
            texto += f" · {pendentes} pendente(s)"
        self.log(texto)

    def _reprocessar_pendentes(self) -> None:
        """Libera os pendentes do banco e tenta de novo (ex.: após corrigir IA)."""
        pasta = getattr(self, "pasta_selecionada", config.ENTRADA)
        destino = config.BASE_DIR / "notas_consolidadas.xlsx"
        provedor_ia = None
        if self.usar_ia.get():
            provedor_ia = self.provedor.get()
        df = notas_fiscais.reprocessar_pendentes(pasta, destino, self.banco,
                                                 provedor_ia=provedor_ia)
        if df.empty:
            self.log("Nenhum pendente para reprocessar — se o arquivo já "
                     "saiu da pasta de entrada, mova-o de volta antes.")
            return
        status = df["Status"].astype(str)
        pendentes = int(status.str.startswith("pendente").sum())
        resolvidos = int(status.str.startswith("ok").sum())
        texto = (f"Reprocessado(s): {len(df)} documento(s) — {resolvidos} "
                 f"agora ok, {pendentes} ainda pendente(s).")
        self.log(texto)

    def _gerar_relatorio(self) -> None:
        planilha = config.BASE_DIR / "notas_consolidadas.xlsx"
        if not planilha.exists():
            self.log("Nenhuma planilha encontrada — processe as notas antes.")
            return
        destino = relatorios.gerar_resumo(planilha)
        self.log(f"Relatório gerado: {destino}")

    def _rotina_completa(self) -> None:
        resultado = executar_rotina_notas()
        resumo = ", ".join(f"{e['nome']}={e['status']}"
                           for e in resultado["etapas"])
        self.log(f"Rotina completa [{resultado['status']}]: {resumo}")

    def _organizar_arquivos(self) -> None:
        movidos = arquivos.classificar_pasta(config.ENTRADA,
                                             config.ARQUIVOS / "entrada")
        self.log(f"{len(movidos)} arquivo(s) classificado(s)")

    def _abrir_relatorios(self) -> None:
        config.RELATORIOS.mkdir(parents=True, exist_ok=True)
        import os
        os.startfile(config.RELATORIOS)

    def _aba_monitoramento(self) -> None:
        aba = self.abas.tab("Monitoramento")

        # ---------- pastas ----------
        ctk.CTkLabel(aba, text="Monitor de pastas",
                     font=("Arial", 15, "bold")).pack(anchor="w", padx=12,
                                                       pady=(12, 2))
        ctk.CTkLabel(
            aba,
            text="Varre a pasta de entrada em intervalos curtos e processa "
                 "automaticamente os documentos novos (com deduplicação).",
            wraplength=760, justify="left").pack(anchor="w", padx=12)

        linha = ctk.CTkFrame(aba, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(linha, text=f"Pasta: {config.ENTRADA}",
                     anchor="w").pack(side="left")
        ctk.CTkButton(linha, text="Abrir pasta", width=90,
                      command=self._abrir_pasta_entrada).pack(side="left",
                                                              padx=8)
        ctk.CTkLabel(linha, text="A cada").pack(side="left", padx=(12, 4))
        self.intervalo_entry = ctk.CTkEntry(linha, width=45)
        self.intervalo_entry.insert(0, "1")
        self.intervalo_entry.pack(side="left")
        ctk.CTkLabel(linha, text="min").pack(side="left", padx=4)
        self.btn_monitor_pasta = ctk.CTkButton(
            linha, text="Ativar monitor de pasta",
            command=self._alternar_monitor_pasta)
        self.btn_monitor_pasta.pack(side="left", padx=12)
        self.status_monitor_pasta = ctk.CTkLabel(linha, text="", width=170,
                                                 anchor="w")
        self.status_monitor_pasta.pack(side="left")

        # ---------- e-mails ----------
        ctk.CTkLabel(aba, text="Monitor de e-mails (IMAP)",
                     font=("Arial", 15, "bold")).pack(anchor="w", padx=12,
                                                       pady=(16, 2))
        ctk.CTkLabel(
            aba,
            text="Baixa anexos (pdf, xml, xlsx, imagens) das mensagens não "
                 "lidas para a pasta de entrada. A senha fica no cofre do "
                 "Windows. Lista de remetentes autorizados = proteção extra.",
            wraplength=760, justify="left").pack(anchor="w", padx=12)

        grade = ctk.CTkFrame(aba, fg_color="transparent")
        grade.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(grade, text="Servidor IMAP:").grid(row=0, column=0,
                                                        sticky="w")
        self.email_servidor = ctk.CTkEntry(grade, width=180)
        self.email_servidor.insert(0, "imap.gmail.com")
        self.email_servidor.grid(row=0, column=1, padx=6, pady=3, sticky="w")
        ctk.CTkLabel(grade, text="Porta:").grid(row=0, column=2, sticky="w")
        self.email_porta = ctk.CTkEntry(grade, width=60)
        self.email_porta.insert(0, "993")
        self.email_porta.grid(row=0, column=3, padx=6, pady=3, sticky="w")

        ctk.CTkLabel(grade, text="Usuário:").grid(row=1, column=0, sticky="w")
        self.email_usuario = ctk.CTkEntry(grade, width=260)
        self.email_usuario.grid(row=1, column=1, padx=6, pady=3, sticky="w")
        ctk.CTkLabel(grade, text="Senha:").grid(row=1, column=2, sticky="w")
        self.email_senha = ctk.CTkEntry(grade, width=180, show="•")
        self.email_senha.grid(row=1, column=3, padx=6, pady=3, sticky="w")

        ctk.CTkLabel(grade, text="Remetentes autorizados:").grid(row=2,
                                                                 column=0,
                                                                 sticky="w")
        self.email_autorizados = ctk.CTkEntry(grade, width=500)
        self.email_autorizados.grid(row=1 + 1, column=1, columnspan=3,
                                    padx=6, pady=3, sticky="w")
        ctk.CTkLabel(grade, text="(vazio = todos; separe por vírgulas)",
                     text_color="gray").grid(row=3, column=0, sticky="w")

        acoes = ctk.CTkFrame(aba, fg_color="transparent")
        acoes.pack(fill="x", padx=12, pady=6)
        ctk.CTkButton(acoes, text="Salvar configuração",
                      command=self._salvar_email_config).pack(side="left",
                                                              padx=(0, 6))
        ctk.CTkButton(acoes, text="Testar conexão",
                      command=lambda: self._em_thread(self._testar_email)
                      ).pack(side="left", padx=6)
        ctk.CTkButton(acoes, text="Listar mensagens",
                      command=lambda: self._em_thread(self._listar_emails)
                      ).pack(side="left", padx=6)
        ctk.CTkButton(acoes, text="Baixar anexos agora",
                      command=lambda: self._em_thread(self._baixar_anexos)
                      ).pack(side="left", padx=6)
        self.btn_monitor_email = ctk.CTkButton(
            acoes, text="Ativar monitor de e-mail",
            command=self._alternar_monitor_email)
        self.btn_monitor_email.pack(side="left", padx=6)

        self.status_monitor_email = ctk.CTkLabel(aba, text="", anchor="w")
        self.status_monitor_email.pack(fill="x", padx=12)

        self._carregar_config_monitor()
        self._atualizar_status_monitores()

    # ---------- monitoramento: pastas ----------

    def _abrir_pasta_entrada(self) -> None:
        import os
        config.ENTRADA.mkdir(parents=True, exist_ok=True)
        os.startfile(config.ENTRADA)

    def _alternar_monitor_pasta(self) -> None:
        if self.agendador.esta_ativo("monitor_pasta"):
            self.agendador.remover("monitor_pasta")
            self.log("Monitor de pasta desativado")
        else:
            try:
                minutos = int(self.intervalo_entry.get())
                self.agendador.adicionar_intervalo("monitor_pasta", minutos)
            except (ValueError, KeyError) as erro:
                self.log(f"Não ativou o monitor: {erro}")
                return
            if not self._agendamento_ativo:
                self.agendador.iniciar()
                self._agendamento_ativo = True
                self.btn_agendar.configure(text="Desativar agendamento")
            self.log(f"Monitor de pasta ativo — a cada {minutos} min")
        self._atualizar_status_monitores()
        self._atualizar_jobs()

    # ---------- monitoramento: e-mails ----------

    def _carregar_config_monitor(self) -> None:
        from modules.email_monitor import configuracao
        cfg = configuracao(self.banco)
        self.email_servidor.delete(0, "end")
        self.email_servidor.insert(0, cfg["servidor"])
        self.email_porta.delete(0, "end")
        self.email_porta.insert(0, str(cfg["porta"]))
        self.email_usuario.delete(0, "end")
        self.email_usuario.insert(0, cfg["usuario"])
        self.email_autorizados.delete(0, "end")
        self.email_autorizados.insert(0, ", ".join(cfg["autorizados"]))

    def _salvar_email_config(self) -> None:
        from modules.email_monitor import salvar_configuracao
        try:
            porta = int(self.email_porta.get())
        except ValueError:
            self.log("Porta IMAP inválida.")
            return
        salvar_configuracao(
            self.banco,
            self.email_servidor.get(),
            porta,
            self.email_usuario.get(),
            self.email_senha.get(),          # vazio = mantém a senha atual
            self.email_autorizados.get(),
        )
        self.email_senha.delete(0, "end")
        self.log("Configuração de e-mail salva (senha no cofre do Windows).")

    def _testar_email(self) -> None:
        import imaplib
        from modules.email_monitor import configuracao, _senha
        cfg = configuracao(self.banco)
        if not cfg["usuario"]:
            self.log("Informe o usuário de e-mail antes de testar.")
            return
        try:
            with imaplib.IMAP4_SSL(cfg["servidor"], cfg["porta"]) as imap:
                imap.login(cfg["usuario"], _senha(cfg["usuario"]))
                total = imap.select("INBOX")[1][0].decode()
            self.log(f"Conexão IMAP OK — {total} mensagem(ns) na caixa.")
        except Exception as erro:
            self.log(f"Falha na conexão IMAP: {erro}")

    def _listar_emails(self) -> None:
        from modules.email_monitor import listar_mensagens
        try:
            mensagens = listar_mensagens(self.banco, limite=15)
        except Exception as erro:
            self.log(f"Não listei mensagens: {erro}")
            return
        if not mensagens:
            self.log("Nenhuma mensagem não lida.")
            return
        for msg in mensagens:
            marca = "" if msg["autorizado"] else " [NÃO AUTORIZADO]"
            self.log(f"E-mail {msg['uid']}: {msg['de']} — "
                     f"{msg['assunto']}{marca}")

    def _baixar_anexos(self) -> None:
        from modules.email_monitor import baixar_anexos, preparar_resposta, \
            listar_mensagens
        try:
            resposta = baixar_anexos(banco=self.banco)
        except Exception as erro:
            self.log(f"Não baixei anexos: {erro}")
            return
        self.log(f"{len(resposta['baixados'])} anexo(s) baixado(s) para a "
                 f"pasta de entrada")
        for nome in resposta["baixados"]:
            self.log(f"  ↓ {nome}")
        if resposta["ignoradas"]:
            self.log(f"{len(resposta['ignoradas'])} remetente(s) não "
                     f"autorizado(s) — mensagens ignoradas")
        # prepara rascunhos de resposta para revisão humana
        try:
            for msg in listar_mensagens(self.banco, limite=3):
                if msg["autorizado"]:
                    caminho = preparar_resposta(msg, self.banco)
                    self.log(f"Rascunho de resposta: {caminho.name}")
        except Exception:
            pass

    def _alternar_monitor_email(self) -> None:
        if self.agendador.esta_ativo("monitor_email"):
            self.agendador.remover("monitor_email")
            self.log("Monitor de e-mail desativado")
        else:
            try:
                minutos = max(1, int(self.intervalo_entry.get()))
                self.agendador.adicionar_intervalo("monitor_email", minutos)
            except (ValueError, KeyError) as erro:
                self.log(f"Não ativou o monitor: {erro}")
                return
            if not self._agendamento_ativo:
                self.agendador.iniciar()
                self._agendamento_ativo = True
                self.btn_agendar.configure(text="Desativar agendamento")
            self.log(f"Monitor de e-mail ativo — a cada {minutos} min")
        self._atualizar_status_monitores()
        self._atualizar_jobs()

    def _atualizar_status_monitores(self) -> None:
        from modules.email_monitor import configuracao
        pasta_on = self.agendador.esta_ativo("monitor_pasta")
        email_on = self.agendador.esta_ativo("monitor_email")
        self.btn_monitor_pasta.configure(
            text="Desativar monitor de pasta" if pasta_on
            else "Ativar monitor de pasta")
        self.btn_monitor_email.configure(
            text="Desativar monitor de e-mail" if email_on
            else "Ativar monitor de e-mail")
        self.status_monitor_pasta.configure(
            text="ATIVO" if pasta_on else "desligado",
            text_color="#7FD77F" if pasta_on else "gray")
        cfg = configuracao(self.banco)
        if email_on:
            texto = ("ATIVO" if cfg["usuario"]
                     else "ATIVO (mas e-mail não configurado)")
            cor = "#7FD77F" if cfg["usuario"] else "#E0A030"
        else:
            texto, cor = "desligado", "gray"
        self.status_monitor_email.configure(text=f"Monitor de e-mail: {texto}",
                                            text_color=cor)

    # ---------- IA ----------

    def _provedor_mudou(self, escolhido: str) -> None:
        self.modelo.configure(values=MODELOS[escolhido])
        self.modelo.set(MODELOS[escolhido][0])
        salva = chaves.obter_chave(escolhido)
        self.chave_entry.delete(0, "end")
        if salva:
            self.chave_entry.insert(0, salva[:4] + "…" if len(salva) > 8 else "")

    def _salvar_chave(self) -> None:
        from ai import analisador
        chave = self.chave_entry.get().strip()
        if not chave or "…" in chave:
            self.aba_ia_status.configure(text="Cole a chave completa para salvar.",
                                         text_color="#E0A030")
            return
        chaves.salvar_chave(self.provedor.get(), chave)
        self.chave_entry.delete(0, "end")
        self.chave_entry.insert(0, chave[:4] + "…")
        # aproveita para gravar o limite de gastos
        try:
            limite = float(self.limite_entry.get().replace(",", "."))
            analisador.definir_limite(self.banco, limite)
        except ValueError:
            self.aba_ia_status.configure(text="Limite de gastos inválido (use só números).",
                                         text_color="#E0A030")
            return
        self.aba_ia_status.configure(
            text=f"Chave da {self.provedor.get()} salva no cofre do Windows "
                 f"(limite US$ {limite:.2f}/mês).",
            text_color="#7FD77F")
        self.log(f"Credencial {self.provedor.get()} salva no keyring; "
                 f"limite US$ {limite:.2f}/mês.")
        self._atualizar_situacao_ia()

    def _carregar_config_ia(self) -> None:
        from ai import analisador
        situacao = analisador.situacao_ia(self.banco)
        if situacao["autorizado"]:
            self.autoriza_ia.select()
        self.limite_entry.delete(0, "end")
        self.limite_entry.insert(0, f"{situacao['limite_usd']:.2f}")
        chave_salva = chaves.obter_chave(self.provedor.get())
        if chave_salva:
            self.chave_entry.delete(0, "end")
            self.chave_entry.insert(0, chave_salva[:4] + "…")
        self._atualizar_situacao_ia()

    def _alternar_autorizacao(self) -> None:
        from ai import analisador
        ativo = bool(self.autoriza_ia.get())
        analisador.definir_autorizacao(self.banco, ativo)
        self.log("Envio de documentos à IA " + ("AUTORIZADO pela empresa"
                                                if ativo else "bloqueado"))
        self._atualizar_situacao_ia()

    def _atualizar_situacao_ia(self) -> None:
        from ai import analisador
        situacao = analisador.situacao_ia(self.banco)
        texto = (f"Situação: {'AUTORIZADO' if situacao['autorizado'] else 'não autorizado'} · "
                 f"gasto {situacao['mes']}: US$ {situacao['gasto_usd']:.4f} "
                 f"de US$ {situacao['limite_usd']:.2f}")
        cor = "#7FD77F" if situacao["autorizado"] else "#E0A030"
        self.situacao_ia.configure(text=texto, text_color=cor)

    def _analisar_documento_ia(self) -> None:
        arquivo = filedialog.askopenfilename(
            title="Selecionar documento para análise com IA",
            filetypes=[("Documentos", "*.pdf *.xml *.png *.jpg *.jpeg")])
        if not arquivo:
            return
        from ai import analisador
        try:
            resultado = analisador.analisar_documento(
                arquivo, self.provedor.get(), self.modelo.get(),
                banco=self.banco)
        except Exception as erro:
            self.log(f"IA não analisou: {erro}")
            self._atualizar_situacao_ia()
            return
        conf = resultado.get("confianca", 0)
        self.log(f"IA ({self.provedor.get()}) → nº {resultado.get('numero')}, "
                 f"CNPJ {resultado.get('cnpj')}, R$ {resultado.get('valor')}, "
                 f"confiança {conf:.2f}")
        if resultado.get("duvidas"):
            self.log("Dúvidas apontadas: " + "; ".join(resultado["duvidas"]))
        self._atualizar_situacao_ia()

    def _testar_ia(self) -> None:
        provedor = self.provedor.get()
        chave = self.chave_entry.get().strip()
        if not chave or "…" in chave:
            chave = chaves.obter_chave(provedor)
        try:
            adaptador = criar_adaptador(provedor, chave, self.modelo.get())
            ok, mensagem = adaptador.testar_conexao()
        except Exception as erro:
            ok, mensagem = False, str(erro)
        cor = "#7FD77F" if ok else "#E06060"
        self.aba_ia_status.configure(text=mensagem, text_color=cor)
        self.log(f"Teste de IA ({provedor}): {mensagem}")

    # ---------- histórico ----------

    def _atualizar_historico(self) -> None:
        linhas = self.banco.listar_execucoes(120)
        self.historico.configure(state="normal")
        self.historico.delete("1.0", "end")
        for linha in linhas:
            self.historico.insert(
                "end",
                f"{linha['criado_em']}  [{linha['status']}]  "
                f"{linha['modulo']}/{linha['acao']}  {linha['detalhe']}\n",
            )
        self.historico.configure(state="disabled")

    # ---------- utilitários ----------

    def _em_thread(self, funcao) -> None:
        """Executa trabalho pesado fora da thread da interface."""

        def rodar():
            try:
                funcao()
            except Exception:
                self.log("ERRO: " + traceback.format_exc(limit=1).strip())
            finally:
                self.after(0, self._atualizar_historico)

        threading.Thread(target=rodar, daemon=True).start()

    def log(self, mensagem: str) -> None:
        from datetime import datetime
        linha = LOG_MODELO.format(hora=datetime.now().strftime("%H:%M:%S"),
                                  status="INFO", mensagem=mensagem)
        self.log_box.configure(state="normal")
        self.log_box.insert("end", linha + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.status.configure(text=mensagem)

    def _log_e_status(self, mensagem: str) -> None:
        self.log(mensagem)

    def _ao_fechar(self) -> None:
        if self._agendamento_ativo:
            self.agendador.parar()
        self.destroy()


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
