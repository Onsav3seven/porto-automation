# Manual do Usuário — Porto Automations AI

**Versão do software:** 1.2.0
**Para:** empresa cliente (uso administrativo e fiscal)
**Plataforma:** Windows 10/11 (64 bits)

---

## 1. O que é o Porto Automations AI

O Porto Automations AI é um aplicativo de desktop para Windows que
**automatiza tarefas administrativas repetitivas**:

- leitura de notas fiscais eletrônicas (XML, PDF e imagens escaneadas
  via OCR) com virada para planilha Excel consolidada;
- relatórios por emitente com indicadores e gráfico;
- organização automática de arquivos em pastas;
- monitoramento de pasta de entrada e de caixa de e-mail (IMAP) —
  baixa anexos sozinho em intervalos configuráveis;
- rotinas agendadas (diárias ou por intervalo), com ou sem o app
  aberto;
- montagem de fluxos próprios com etapas prontas;
- interpretação de documentos ilegíveis com inteligência artificial
  (OpenAI, Gemini ou Claude), sempre com autorização e limite de gastos.

**Princípios do produto:**

1. **Nada é lançado errado.** Documento com dado inconsistente fica
   *pendente de revisão* — nunca é lançado automaticamente.
2. **Nada sai sem gente no comando.** Envio de e-mail exige confirmação
   humana explícita; uso de IA exige autorização e limite mensal.
3. **Tudo fica registrado.** Cada operação aparece na aba *Histórico*
   (auditoria).
4. **Seus dados ficam na sua máquina.** Não há servidor do fabricante;
   o banco de dados e os arquivos ficam numa pasta do seu usuário.

---

## 2. Instalação

1. Obtenha o arquivo `PortoAutomations-Setup-1.2.0.exe` (entregue pelo
   fornecedor ou baixado do repositório/Release).
2. Dê dois cliques nele. Não é preciso ser administrador do computador.
3. Avance no assistente. Opcionalmente marque **"Criar ícone na Área de
   Trabalho"**.
4. Ao final, marque **"Executar Porto Automations AI"** e clique em
   *Concluir*.

**Onde instala:** `%LOCALAPPDATA%\Programs\PortoAutomations\`
**Onde ficam os seus dados:** `%USERPROFILE%\PortoAutomations\`
(planilhas, relatórios, banco `porto.db` e a pasta `entrada`).

> **Importante:** desinstalar o programa **não apaga** a pasta de
> dados. Seus documentos e o histórico permanecem.

---

## 3. Primeiros passos (10 minutos)

1. **Abra o programa** (ícone na Área de Trabalho ou menu Iniciar).
2. Gere documentos de teste (opcional): no instalador há uma pasta
   `sample_data` — ou peça ao fornecedor um lote de exemplo.
3. Copie os XMLs/PDFs para a pasta de entrada:
   `%USERPROFILE%\PortoAutomations\entrada`
   (botão **"Pasta padrão"** na aba *Notas Fiscais* mostra o caminho e
   **"Selecionar pasta de entrada"** permite usar outra pasta).
4. Na aba **Notas Fiscais**, clique em **"Processar notas"**.
5. Veja o resultado na linha de status e no rodapé; os detalhes ficam
   na aba **Histórico**.
6. Na aba **Relatórios**, clique em **"Gerar relatório"** para obter o
   Excel com resumo e gráfico.

Pronto — esse é o fluxo básico do dia a dia.

---

## 4. As 8 abas

| Aba | Serve para |
|---|---|
| Notas Fiscais | Ler XML/PDF/imagem, gerar a planilha, reprocessar pendentes |
| Relatórios | Gerar o Excel de resumo por emitente (com gráfico) |
| Arquivos | Classificar documentos em pastas por tipo/mês |
| Fluxos | Montar rotinas próprias com etapas do catálogo |
| Agendamento | Rodar rotinas em horário fixo ou por intervalo |
| Monitoramento | Monitor de pasta + monitor de e-mail (IMAP) |
| IA | Chave de API, autorização, limite de gastos, testes |
| Histórico | Auditoria de tudo que aconteceu (auditoria) |

---

## 5. Notas fiscais

### 5.1 Processar

**"Processar notas"** varre a pasta de entrada e, para cada arquivo:

1. calcula o código SHA-256 do conteúdo — se já foi processado antes,
   **ignora** (nunca duplica lançamento);
2. lê o documento:
   - **XML** → dados estruturados (número, CNPJ, emitente, valor…);
   - **PDF com camada de texto** → extração direta;
   - **PDF/imagem escaneada** → OCR (Tesseract, idioma português);
3. valida: número presente, **CNPJ com dígitos verificadores corretos**
   (Módulo 11), valor > 0, data presente e — em XML —
   **assinatura digital** conferida (digest + RSA);
4. se algo estiver errado → **pendente de revisão** (com o motivo);
5. grava tudo na planilha `notas_consolidadas.xlsx`.

### 5.2 Pendentes e reprocessamento

Documentos pendentes aparecem na planilha com `Status = "pendente: …"`
e o motivo. **Nunca são lançados automaticamente.**

Após corrigir o problema (por exemplo, configurar a IA na aba *IA*),
clique em **"Reprocessar pendentes"**:

- só os pendentes são liberados para nova tentativa;
- documentos já lançados como *ok* continuam bloqueados (não duplica);
- a planilha consolidada é **atualizada por fusão** — nada do que já
  foi lançado é apagado.

> Se o arquivo pendente já tiver saído da pasta de entrada (foi
> arquivado), mova-o de volta para a pasta de entrada antes.

### 5.3 Validação fiscal (o que é conferido)

- **CNPJ:** tamanho **e** dígitos verificadores (dígito errado =
  pendente).
- **Assinatura digital do XML:** o corpo da nota (`infNFe`) é
  canonizado (C14N 1.0) e o hash comparado ao `DigestValue`; depois a
  assinatura RSA do `SignedInfo` é verificada com o certificado
  embutido no próprio XML. Qualquer alteração após a assinatura →
  pendente.
- XML **sem** assinatura (arquivos de demonstração) é aceito por
  padrão. Para **exigir** assinatura em produção, ative a chave
  `nfe_exigir_assinatura` = `1` no banco (fale com o suporte).

> **Limitação declarada:** é verificação local. Não consulta a cadeia
> de certificados nem a revogação na SEFAZ, e não cobre NFC-e/CT-e nem
> regras estaduais. Não substitui validador fiscal homologado.

### 5.4 Opção de IA

Marque **"Usar IA como fallback nos documentos pendentes"** (aba
*Notas Fiscais*) para que o provedor tente interpretar documentos que
falharam na leitura ou na validação — apenas se a autorização da aba
*IA* estiver ativa e o limite não estourado.

---

## 6. Relatórios

- **"Gerar relatório"** → cria Excel com uma linha por emitente
  (CNPJ, nº de notas, total), ordenado por valor, com **gráfico de
  barras** e cabeçalho formatado. Pasta: `relatorios\`.
- **"Abrir pasta de relatórios"** → abre a pasta no Explorador.
- **"Executar rotina completa"** → processa notas + gera relatório +
  arquiva os documentos de uma vez só.

---

## 7. Arquivos

**"Organizar pasta de entrada"** move os documentos para
`arquivos\` separando por tipo:

```
arquivos\
├── xml\        └── pdf\
├── planilhas\  └── imagens\
```

- nomes já existentes ganham sufixo de hora + contador — **nunca é
  sobrescrito**;
- arquivos ficam fora da pasta de entrada e por isso deixam de ser
  reprocessados.

---

## 8. Fluxos personalizados (aba Fluxos)

Monte rotinas próprias com etapas prontas:

1. dê um **Nome do fluxo**;
2. no **Catálogo de etapas**, escolha e clique **"Adicionar etapa →"**
   (repita);
3. reordene com **↑ ↓** e remova com **×** (máx. 30 etapas);
4. **"Salvar fluxo"**;
5. **"Executar agora"** ou agende na aba *Agendamento* (aparece como
   *Fluxo: nome*).

**Etapas disponíveis:** Baixar anexos de e-mail · Processar notas ·
Gerar relatório com gráfico · Classificar arquivos da entrada ·
Consolidar planilhas.

Etapa marcada como **opcional** não interrompe o fluxo se falhar; as
demais são críticas (falha interrompe e o motivo fica no Histórico).
O banco guarda apenas os *ids* das etapas do catálogo — nenhum código
externo é executado.

---

## 9. Agendamento

### 9.1 Com o app aberto

1. Aba **Agendamento** → escolha a **Rotina**, **Hora** e **Min**;
2. **"Agendar"**;
3. **"Ativar agendamento"** (ou **"Desativar"** para pausar);
4. **"Executar em 10 segundos"** serve para testar.

Rotinas fixas: *Notas fiscais → planilha → relatório (diária)* e os
dois monitores (que têm aba própria). Fluxos personalizados também
aparecem na lista.

### 9.2 Com o app fechado (Agendador de Tarefas do Windows)

1. Aba **Agendamento** → **"Registrar no Agendador do Windows"**
   (cria a tarefa diária *PortoAutomations - Rotinas*);
2. **"Executar tarefa agora"** para testar;
3. **"Remover tarefa"** para desfazer.

Requisitos: o usuário deve estar logado e o computador ligado na hora
agendada (ou configurar "acordar a máquina" nas opções avançadas do
Agendador de Tarefas).

---

## 10. Monitoramento

### 10.1 Monitor de pasta

- configura o intervalo em minutos (mínimo 1) e **"Ativar monitor de
  pasta"**;
- varre a pasta de entrada e processa só o que é **novo** (deduplicação
  por hash);
- se a pasta não existir, ele cria.

### 10.2 Monitor de e-mail (IMAP)

Preencha na aba *Monitoramento*:

| Campo | Exemplo (Gmail) |
|---|---|
| Servidor IMAP | `imap.gmail.com` |
| Porta | `993` |
| Usuário | `financeiro@suaempresa.com.br` |
| Senha | senha do e-mail (ou senha de app do Gmail) |
| Remetentes autorizados | `fornecedor@x.com.br, contador@y.com` (vazio = todos) |

- **"Salvar configuração"** — a senha vai para o **cofre de
  credenciais do Windows** (serviço `PortoAutomationsEmail`), nunca
  para o código nem para o banco;
- **"Testar conexão"**, **"Listar mensagens"**, **"Baixar anexos
  agora"**;
- **"Ativar monitor de e-mail"** → baixa anexos (`.pdf`, `.xml`,
  `.xlsx`, imagens, `.csv`, `.txt`) das mensagens **não lidas** para a
  pasta de entrada, de mensagens de remetentes autorizados.

**Segurança do download:** cada anexo é gravado, conferido (tamanho)
e registrado na auditoria **antes** de a mensagem ser marcada como
lida. Se algo falhar, a mensagem **permanece não lida** e será
tentada de novo — nenhum anexo é dado como baixado sem estar íntegro.

> **O programa NUNCA envia e-mail sozinho.** A função de resposta
> exige confirmação humana explícita; você pode gerar um *rascunho*
> revisável na pasta `respostas\`.

---

## 11. Intelência artificial (aba IA)

Uso é **opcional**. Para ativar:

1. **Provedor:** OpenAI, Gemini ou Claude;
2. **Modelo:** escolha na lista;
3. **Chave de API:** cole e clique **"Salvar chave no cofre do
   Windows"** (fica no Credential Manager — nunca no projeto);
4. **Limite de gastos (US$/mês):** valor numérico (padrão US$ 10);
5. marque **"Autorizo o envio de documentos à IA (obrigatório)"**;
6. **"Testar conexão"** para validar.

**Como é cobrado:** o programa registra o **consumo real de tokens**
reportado pelo provedor e calcula o gasto com uma tabela de preços por
modelo (`ai/analisador.py`). Sem consumo informado, usa a estimativa
configurada. O custo de cada chamada aparece na aba *Histórico*
(`custo=US$ …`). Ao atingir o limite mensal, as chamadas são
**bloqueadas** até o limite ser aumentado.

**Validação:** a resposta da IA passa por validação estrutural
(Pydantic) antes de chegar à planilha — CNPJ malformado é rejeitado e
o documento continua pendente.

---

## 12. Histórico (auditoria)

Cada ação vira uma linha: **hora, status, módulo/ação, detalhe**.
Exemplos de eventos registrados:

- processamento de notas, duplicatas ignoradas, pendentes;
- chamadas de IA com **custo apurado**;
- baixar anexos (gravados, falhas, remetentes ignorados);
- agendamentos criados/removidos, execuções e erros;
- salvamento/execução de fluxos personalizados.

Use **"Atualizar histórico"** para recarregar. Para auditoria formal,
faça backup do banco (ver §14).

---

## 13. Rotina recomendada para a empresa

**Diariamente (ou via monitor, sem ninguém abrir nada):**

1. monitor de e-mail baixa os anexos → caem na pasta `entrada`;
2. monitor de pasta (ou rotina diária) processa as notas;
3. pendentes aparecem com o motivo → responsável revisa e clica em
   **"Reprocessar pendentes"**;
4. relatório gerado automaticamente (se a rotina incluir a etapa);
5. no fim do mês: conferir a aba *Histórico* e o gasto de IA.

**Sugestão de agendamento único:** rotina *Notas fiscais → planilha →
relatório (diária)* às 18:00 + *Registrar no Agendador do Windows*.

---

## 14. Segurança e boas práticas

- **Senhas/chaves** ficam no cofre de credenciais do Windows
  (`keyring`), sob os serviços `PortoAutomationsAI` e
  `PortoAutomationsEmail`. Não compartilhe a conta do usuário Windows.
- **IA:** autorize apenas se a empresa aceitar enviar os documentos ao
  provedor escolhido; mantenha o limite mensal baixo o suficiente.
- **E-mail:** mantenha a lista de *Remetentes autorizados* preenchida
  para baixar anexo só de quem vocês confiam.
- **Backup semanal** da pasta `%USERPROFILE%\PortoAutomations\`
  (principalmente `porto.db` e `relatorios\`). Restaurar = copiar a
  pasta de volta.
- **Dados fiscais** não saem da máquina, exceto o que vocês enviarem
  explicitamente à IA.
- O programa **não** exclui seus documentos: classificação apenas
  *move* arquivos.

---

## 15. Solução de problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| "E-mail não configurado" | aba Monitoramento vazia | preencher servidor/usuário/senha e salvar |
| "Limite mensal de IA atingido" | limite atingido | aba IA → aumentar o limite |
| "Envio de documentos à IA não autorizado" | checkbox desmarcado | marcar a autorização na aba IA |
| "Chave de API ausente" | chave não salva | colar chave → "Salvar chave no cofre do Windows" |
| PDF escaneado fica pendente | OCR indisponível | instalar Tesseract com dados `por` (orientação do suporte) |
| Pendente com "assinatura inválida" | XML alterado/não é NF-e válida | revisar manualmente com o contador — não forçar lançamento |
| Pendente com "CNPJ inválido" | dígito verificador errado | conferir o CNPJ com o emissor |
| Nota não aparece na planilha | arquivo já processado | é deduplicação; use "Reprocessar pendentes" se preciso |
| "Nenhum pendente para reprocessar" | arquivo saiu da pasta | mover de volta para `entrada` |
| Nada roda com o app fechado | tarefa não registrada | aba Agendamento → "Registrar no Agendador do Windows" |
| Tarefa não executa | usuário deslogado/PC desligado | manter usuário logado; ver propriedades da tarefa |
| App não abre após atualização | instalação incompleta | reinstalar o setup (os dados ficam) |
| Dúvida sobre o que houve | — | aba **Histórico** — tudo está lá |

---

## 16. Requisitos e limites

**Requisitos:** Windows 10/11 64 bits; conexão apenas para IA/e-mail;
Tesseract OCR opcional (para escaneados); nenhuma conta obrigatória.

**Limites conhecidos (versão 1.2.0):**

- formatos: XML, PDF, PNG/JPG (NF-e modelo 55 em diante; NFC-e/CT-e e
  regras estaduais ainda não);
- verificação de assinatura local (sem cadeia/revogação SEFAZ);
- fluxos de até 30 etapas, 5 etapas de catálogo;
- agendador do Windows: executa uma rotina diária
  (`PortoAutomations - Rotinas`);
- gasto de IA usa tabela de preços interna — confira o extrato do
  provedor como fonte oficial.

---

## 17. Suporte

1. Aba **Histórico** → localize a linha de erro (hora + módulo/ação).
2. Envie ao suporte: versão (1.2.0), trecho do Histórico e, se
   possível, captura de tela.
3. Repositório do projeto:
   `https://github.com/portokami-boop/PortoAutomations`
4. Instalador oficial desta versão:
   `PortoAutomations-Setup-1.2.0.exe` (Release `v1.2.0`).

---

*Porto Automations AI 1.2.0 — Manual do Usuário. Ed. 2026-11-16.
Desenvolvido por Fernando Vidal Porto.*
