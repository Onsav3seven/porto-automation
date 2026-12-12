# Porto Automations AI

Software de automação administrativa para Windows: lê notas fiscais,
organiza planilhas, agenda rotinas, gera relatórios e usa inteligência
artificial para interpretar documentos. Sem servidor próprio e sem
mensalidade obrigatória — cada empresa guarda os próprios dados.

## Requisitos

- Python 3.12
- Windows 10/11 (a interface usa CustomTkinter)
- Opcional: Tesseract OCR para leitura de imagens e PDFs digitalizados
  (`winget install UB-Mannheim.TesseractOCR` + idioma `por` em
  `%LOCALAPPDATA%\TesseractOCR\tessdata` — o app configura sozinho)
- Opcional: chave de API de IA (OpenAI, Gemini ou Claude)

## Instalação

```powershell
cd PortoAutomations
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Executar

```powershell
.\.venv\Scripts\python.exe main.py
```

## Manual do usuário

O manual da empresa cliente está em [`MANUAL.md`](MANUAL.md) (fonte) e
em PDF em [`docs/Manual-de-Uso-PortoAutomations-<versão>.pdf`](docs/)
(gerado, 8 páginas — instalação, as 8 abas, pendentes, agendamento,
IA, segurança, solução de problemas e limites). O PDF também é
anexado ao Release correspondente no GitHub.

Para regenerar o PDF após alterar o `MANUAL.md`:

```powershell
.\.venv\Scripts\python.exe scripts\gerar_manual_pdf.py
```

## Primeiro marco: 10 notas → planilha → relatório

```powershell
# 1. gera 10 XMLs de exemplo (8 válidos e 2 pendentes de revisão)
.\.venv\Scripts\python.exe scripts\gerar_notas_exemplo.py

# 2. copia para a pasta de entrada padrão
Copy-Item sample_data\notas\*.xml "$env:USERPROFILE\PortoAutomations\entrada\" -Force

# 3. no app: aba "Notas Fiscais" → "Processar notas"
# 4. aba "Relatórios" → "Gerar relatório"
```

A pasta de trabalho padrão é `%USERPROFILE%\PortoAutomations\`
(entrada, processados, pendentes, relatórios, arquivos e o banco
`porto.db`). Pode ser alterada com a variável de ambiente
`PORTO_BASE_DIR`.

## Validação fiscal

- **CNPJ** é validado pelo tamanho **e pelos dígitos verificadores**
  (Módulo 11 da Receita) — CNPJ com dígitos trocados fica pendente.
- **Assinatura digital do XML** (`modules/assinatura.py`): confere o
  digest SHA-1/SHA-256 do `infNFe` (C14N 1.0) e a assinatura RSA do
  `SignedInfo` com o certificado embutido no próprio XML. Qualquer
  adulteração após a assinatura → **pendente, nunca lançado**.
  - XML **sem** assinatura (demonstrações/testes) é aceito por padrão;
    para exigir: chave `nfe_exigir_assinatura` = `1` no SQLite
    (`assinatura.exigir_assinatura(banco, True)`).
  - Verificação local: **não** consulta cadeia/revogação da SEFAZ.
- **Reprocessar pendentes:** botão na aba *Notas Fiscais*. A
  deduplicação por hash bloqueia nova tentativa automática (mesmo depois
  de corrigir a IA); o botão libera explicitamente só os registros
  `pendente` e processa de novo — documentos já lançados (`ok`)
  continuam bloqueados e a planilha consolidada é **atualizada por
  fusão** (nunca sobrescreve o que já foi lançado).

## Testes

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
## Agendamento

- **Com o app aberto:** aba *Agendamento* → escolha a rotina, hora e
  minuto → *Agendar*. Os jobs ficam **persistidos no SQLite** e voltam
  sozinhos na próxima abertura (o agendador liga automaticamente).
- **Com o app fechado:** clique em *Registrar no Agendador do Windows* —
  a tarefa `PortoAutomations - Rotinas` roda `PortoAutomations.exe
  --agendador` (ou `agendador_daemon.py` em desenvolvimento) no
  horário definido. Consulte, execute ou remova a tarefa pelos botões
  da própria aba.
- **Teste rápido:** *Executar em 10 segundos* dispara a rotina na hora.
- Falhas em uma rotina são registradas na auditoria e **nunca derrubam**
  o agendador; execuções perdidas por desligamento são respeitadas até
  1 hora depois (*misfire grace time*).
- O computador precisa estar ligado (ou a tarefa configurada para
  acordar a máquina).

## Monitoramento (pastas e e-mails)

Aba **Monitoramento** — dois monitores que rodam como jobs de intervalo
(persistidos no SQLite, como os agendamentos):

- **Monitor de pasta:** varre a pasta de entrada a cada N minutos e
  processa documentos novos automaticamente (deduplicação por SHA-256 —
  arquivo já processado nunca reprocessa). Se a pasta não existir, ela
  é criada.
- **Monitor de e-mail (IMAP):** baixa anexos (`.pdf`, `.xml`, `.xlsx`,
  imagens, `.csv`, `.txt`) das mensagens **não lidas** para a pasta de
  entrada — depois é só ligar o monitor de pasta (ou a rotina diária)
  para processar. Cada anexo é gravado, conferido (tamanho) e registrado
  na auditoria **antes** de a mensagem ser marcada como lida; qualquer
  falha deixa a mensagem não lida para nova tentativa e remove o resto
  parcial. Botões manuais: *Testar conexão*, *Listar mensagens*,
  *Baixar anexos agora*.
- **Senha no cofre do Windows** (serviço `PortoAutomationsEmail`) —
  nunca no código nem no banco. Configuração (servidor, porta, usuário,
  remetentes autorizados) fica no SQLite.
- **Remetentes autorizados:** lista opcional por vírgula; se definida,
  anexos de outros remetentes são **ignorados** e a mensagem permanece
  não lida.
- **Envio de e-mail nunca é automático:** `enviar_resposta()` exige
  `confirmacao_humana=True` (PermissionError caso contrário) e o app
  gera apenas **rascunhos** de resposta (pasta `respostas/`) para você
  revisar e enviar manualmente.
- E-mail não configurado vira erro auditado na aba Histórico — sem
  derrubar o agendador.

## Editor de fluxos

Aba **Fluxos** — monte rotinas próprias com etapas prontas:

- **Catálogo de etapas** (`workflows/catalogo.py`): baixar anexos de
  e-mail, processar notas, gerar relatório, classificar arquivos,
  consolidar planilhas. Cada etapa diz se é **crítica** (falha interrompe
  o fluxo) ou opcional.
- **Montagem:** adicione etapas, reordene (↑ ↓) e remova (✕). Máximo de
  30 etapas. Salve com um nome — o fluxo fica no SQLite (tabela
  `fluxos`).
- **Segurança:** o banco guarda **apenas ids** do catálogo; a leitura
  valida de novo (defesa em profundidade) — código desconhecido é
  rejeitado na gravação *e* na montagem, nunca executado.
- **Execução:** *Executar agora* roda pelo mesmo motor dos fluxos
  fixos (auditoria por etapa, interrupção em falha crítica).
- **Agendamento:** fluxos salvos aparecem no combobox da aba
  *Agendamento* (id `fluxo:Nome`) e podem rodar diariamente ou via
  Agendador de Tarefas do Windows. Se um fluxo agendado for apagado, a
  carga dos jobs o ignora com auditoria em vez de quebrar.

## Credenciais e uso de IA

- As chaves ficam no Credential Manager do Windows (biblioteca `keyring`),
  sob o serviço `PortoAutomationsAI`. Nunca coloque chaves no código nem
  no repositório Git.
- O envio de documentos à IA exige **autorização explícita** (checkbox na
  aba IA), guardada no SQLite — sem ela, nenhuma chamada é feita.
- **Limite de gastos mensal** (US$) é verificado antes de cada chamada;
  ao ser atingido, as chamadas são bloqueadas até o limite ser aumentado.
- **Custo apurado de verdade:** cada adaptador captura o consumo de
  tokens retornado pelo provedor (OpenAI, Gemini, Claude) e o gasto do
  mês é calculado por uma tabela de preços por modelo
  (`ai/analisador.py::PRECO_POR_MILHAO`). Sem consumo informado, cai
  para a estimativa configurada (`ia_custo_por_chamada_usd`). O custo
  de cada chamada aparece na auditoria (`custo=US$ ...`).
- Respostas da IA são validadas com **Pydantic** antes de chegar às
  planilhas; baixa confiança ou CNPJ inválido mantém o documento pendente.
- Na aba "Notas Fiscais", a opção *Usar IA como fallback nos documentos
  pendentes* faz o provedor tentar interpretar documentos que falharam
  na extração ou na validação.
- Toda chamada é registrada na auditoria (aba Histórico).

## Estrutura

```
main.py            inicialização
interface/         janelas e configurações
modules/           notas fiscais, assinatura NF-e, planilhas, arquivos, relatórios, e-mails
ai/                adaptadores (OpenAI, Gemini, Claude) e cofre de chaves
scheduler/         agendamento com APScheduler
database/          SQLite: histórico, auditoria e deduplicação
workflows/         motor de fluxos, catálogo, editor e rotinas
tests/             testes automatizados (pytest)
scripts/           utilitários (gerador de notas de exemplo)
assets/            ícones e recursos visuais
```

## Empacotar o executável

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onedir --windowed `
  --name PortoAutomations main.py
```

O aplicativo fica em `dist\PortoAutomations\`.

## Gerar o instalador (.exe)

Com o [Inno Setup](https://jrsoftware.org/isinfo.php) instalado:

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\PortoAutomations.iss
```

Saída: `installer\Output\PortoAutomations-Setup-1.2.0.exe`

- Instalação **por usuário** (não pede administrador)
- Ícone na Área de Trabalho e menu Iniciar (opcional na instalação)
- Opção para iniciar junto com o Windows
- Dados processados (planilhas, relatórios, banco) ficam em
  `%USERPROFILE%\PortoAutomations\` e **não são apagados** na desinstalação
- Tesseract OCR é dependência opcional — instale com
  `winget install UB-Mannheim.TesseractOCR` para usar OCR

## Avisos

- Validação fiscal local: CNPJ por dígitos verificadores e assinatura
  digital do XML conferidas; **não** substitui validador fiscal completo
  (falta cadeia/revogação da SEFAZ, NFC-e/CT-e e regras estaduais).
- Documentos com dados inconsistentes ficam **pendentes de revisão** em
  vez de serem lançados automaticamente.
- Ações sensíveis (enviar e-mail, excluir arquivos, alterar registros
  financeiros) exigem confirmação humana.
- Nunca envie documentos confidenciais à IA sem autorização da empresa.
