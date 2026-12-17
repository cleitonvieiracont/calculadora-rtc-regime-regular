# Planejamento da reforma tributária com a Calculadora oficial

Ferramentas do escritório para simular CBS/IBS dos clientes com a Calculadora de Tributos da RFB/Serpro
(pacote offline 27/11/2026: API regime geral 1.7.3, banco V0074, Simples Nacional 1.0.2, Split Payment).

> **Resultado é simulação.** O banco do pacote offline tem "vigências antecipadas para testes" (ver `versoes.txt`
> do pacote). A partir de fatos geradores em 2027 a API calcula com as alíquotas nominais que **nós** informamos
> e marca o item como `CALCULO_SIMULADO`.

> **Este repositório é público.** Dados de clientes ficam fora do git (o `.gitignore` já bloqueia
> `planejamento/clientes/*`, exceto o exemplo). Guarde as pastas reais na pasta compartilhada do projeto
> (`/mnt/project-files/clientes/<cliente>/`) ou no seu computador.

## 1. Subir a calculadora

Precisa de Docker (no Mac Apple Silicon: Docker Desktop com Rosetta ligado; a imagem é x86-64 e roda emulada).

```bash
./planejamento/subir-calculadora.sh                     # procura o calculadora.zip sozinho
./planejamento/subir-calculadora.sh ~/Calculadora/calculadora.zip
```

O script importa a imagem (só na primeira vez), cria/reinicia o container e espera a API responder.

| O quê | Endereço |
|---|---|
| Interface web | http://localhost:8088 (troque com `PORTA_UI=...`) |
| API Regime Geral | http://localhost:8080/api/calculadora (Swagger em `/api/swagger-ui.html`) |
| API Split Payment | http://localhost:8081 |
| API Simples Nacional | http://localhost:8082 |

Parar: `docker stop calculadora-container`. Subir de novo: rode o script outra vez.

## 2. Montar a pasta do cliente

Copie `planejamento/clientes/_exemplo/` e preencha:

- **`cliente.json`**: UF, município (código IBGE de 7 dígitos) e os **cenários**. Cada cenário é uma data de fato
  gerador; os mesmos itens rodam em todas, o que permite comparar a transição ano a ano.
  O campo `aliquotas` permite usar alíquotas próprias do cliente para um ano (mesmo formato de `aliquotas.json`).
- **`operacoes.csv`** (separador `;`, pode abrir e salvar no Excel): uma linha por item ou grupo de produtos/serviços.

| Coluna | Obrigatória | Observação |
|---|---|---|
| numero | sim | sequencial |
| descricao | não | só para o relatório |
| ncm / nbs | uma das duas | NCM para mercadoria, NBS para serviço (pontos são removidos) |
| cst, cClassTrib | sim | ex.: `000`/`000001` integral; `200`/`200028` educação (redução 60%) |
| baseCalculo | sim | aceita `1.234,56` |
| quantidade, unidade | quando a classificação pedir | ex.: cesta básica |

Casos com Imposto Seletivo, `tributacaoRegular` ou componentes de base: use `operacoes.json` com a lista de itens
no formato da API (ver `docs/exemplos.md`); ele tem prioridade sobre o CSV.

## 3. Alíquotas nominais (sempre da fonte oficial mais atual)

`planejamento/aliquotas.json` tem um bloco por ano (2027 a 2033) com `cbs`, `ibsEstadual`, `ibsMunicipal`,
`status` (`oficial`, `provisoria` ou `sem_referencia`), `fonte`, `link` e `consultado_em`.

Regra do escritório: **antes de cada simulação**, conferir a versão mais atual em fonte oficial (Receita Federal,
resoluções do Senado no DOU, LC 214/2025 no Planalto) e atualizar o arquivo. Se o ano ainda não tem publicação,
repete-se a referência oficial mais recente com `status: provisoria`; se não houver nada utilizável, fica `null`
e o script para com a explicação. O script avisa quando a consulta tem mais de 7 dias e grava status, fonte,
link e data no `resumo.csv` de cada cenário.

Pontos que a API não faz sozinha:
- informe a alíquota **já com o redutor de 0,1 p.p. da CBS** de 2027-2028 (ela usa o valor recebido como está);
- antes de 2027 a API proíbe alíquotas informadas e usa as do próprio banco de teste.

Para um teste técnico existe `aliquotas.exemplo.json`, com os valores do exemplo da documentação da RFB
(não são alíquotas oficiais).

## 4. Rodar a simulação

```bash
python3 planejamento/simular.py /mnt/project-files/clientes/acme
python3 planejamento/simular.py planejamento/clientes/_exemplo --aliquotas planejamento/aliquotas.exemplo.json
python3 planejamento/simular.py PASTA --cenario 2027        # só um cenário
```

Saídas em `<cliente>/resultados/`:

- `resumo.csv`: um cenário por linha (base, CBS, IBS, IS, carga sobre a base, se foi simulado, versões da API e do banco).
- `<cenario>/itens.csv`: por item, alíquota nominal, redução, alíquota efetiva e valores de CBS, IBS UF e IBS municipal,
  com os erros da API quando houver.
- `<cenario>/requisicao.json` e `resposta.json`: o que foi enviado e a resposta completa, com a memória de cálculo.

O script usa o endpoint de observabilidade: um item com erro (ex.: NCM não vinculada à cClassTrib) não derruba os
demais; ele aparece em `itens.csv` com o código e a descrição do erro.

## O que a ferramenta ainda não cobre

- Simples Nacional (API 8082) e Split Payment (8081): sem cliente de simulação ainda. No Simples, o endpoint por item
  está obsoleto; use `POST http://localhost:8082/api/calculadora/observabilidade/simples-nacional/nao-assistido`
  com `aliquotasEfetivas`.
- Créditos, preço e margem: a calculadora só calcula o débito por item; o confronto débito × crédito e o
  comparativo com PIS/COFINS/ICMS/ISS atuais ficam para a camada de análise.
