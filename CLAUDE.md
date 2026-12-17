# Instruções para o Claude neste repositório

Fork da calculadora oficial da RFB usado pelo escritório para planejamento de reforma tributária (CBS/IBS)
dos clientes. Responda em português, de forma objetiva. Tudo que é do escritório está em `planejamento/`
(leia `planejamento/README.md`); o resto é código oficial e não deve ser alterado.

## Subir a calculadora rapidamente (container de nuvem)

1. `./planejamento/subir-calculadora.sh` — inicia o dockerd se preciso, importa `/mnt/project-files/calculadora.zip`
   (primeira vez ~2 min) e espera a API em http://localhost:8080/api/calculadora.
2. `python3 planejamento/simular.py <pasta do cliente>` — roda os cenários e grava `resultados/`.

## Regras

- Repositório público: nunca commitar dados de cliente. Pastas reais ficam em `/mnt/project-files/clientes/`.
- Fato gerador >= 2027 exige `aliquotasNominais`; antes de 2027 é proibido. Não invente alíquotas:
  se `planejamento/aliquotas.json` estiver com `null`, pergunte ao usuário qual fonte usar.
- O banco do pacote offline tem vigências antecipadas para teste: apresente resultados como simulação.
- Não presuma dados do cliente (regime, NCM/NBS, cClassTrib, município): peça o que faltar.
