#!/usr/bin/env python3
"""Roda as simulações de CBS/IBS de um cliente na Calculadora de Tributos oficial.

Uso:
    python3 planejamento/simular.py CAMINHO/DA/PASTA/DO/CLIENTE [--aliquotas ARQ] [--api URL]

A pasta do cliente contém:
    cliente.json     dados do cliente e cenários (um por data de fato gerador)
    operacoes.csv    itens a simular (separador ';', aceita decimal com vírgula)
      ou operacoes.json  lista de itens no formato da API (para casos com IS, tributacaoRegular etc.)

Para cada cenário, grava em <cliente>/resultados/<cenario>/:
    requisicao.json  o que foi enviado à API
    resposta.json    a resposta completa (com memória de cálculo)
    itens.csv        uma linha por item, com alíquotas, reduções e valores
e um resumo comparando os cenários em <cliente>/resultados/resumo.csv.

Só usa a biblioteca padrão do Python 3.8+.
"""
import argparse
import csv
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

AQUI = Path(__file__).resolve().parent
API_PADRAO = "http://localhost:8080/api/calculadora"
CAMPOS_NUMERICOS = {"baseCalculo", "quantidade"}
CAMPOS_ITEM = ["numero", "ncm", "nbs", "cst", "cClassTrib", "baseCalculo", "quantidade", "unidade"]


def erro(msg):
    sys.exit(f"ERRO: {msg}")


def decimal_br(texto):
    """Aceita 1234.56, 1234,56 e 1.234,56."""
    t = texto.strip().replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation:
        erro(f"valor numérico inválido: {texto!r}")


def ler_json(caminho):
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def ler_itens(pasta):
    """Retorna (itens_para_api, descricoes_por_numero)."""
    js, cs = pasta / "operacoes.json", pasta / "operacoes.csv"
    if js.exists():
        itens = ler_json(js)
        itens = itens["itens"] if isinstance(itens, dict) else itens
        return itens, {i["numero"]: i.pop("descricao", "") for i in itens}
    if not cs.exists():
        erro(f"não encontrei operacoes.csv nem operacoes.json em {pasta}")
    itens, descricoes = [], {}
    with open(cs, encoding="utf-8-sig", newline="") as f:
        for n, linha in enumerate(csv.DictReader(f, delimiter=";"), start=1):
            if not any((v or "").strip() for v in linha.values()):
                continue
            item = {}
            for campo in CAMPOS_ITEM:
                valor = (linha.get(campo) or "").strip()
                if not valor:
                    continue
                if campo == "numero":
                    item[campo] = int(valor)
                elif campo in CAMPOS_NUMERICOS:
                    item[campo] = decimal_br(valor)
                else:
                    item[campo] = valor.replace(".", "") if campo in ("ncm", "nbs") else valor
            item.setdefault("numero", n)
            descricoes[item["numero"]] = (linha.get("descricao") or "").strip()
            itens.append(item)
    if not itens:
        erro(f"{cs} não tem itens")
    return itens, descricoes


DIAS_VALIDADE_CONSULTA = 7


def aliquotas_do_ano(ano, cliente, arq_aliquotas):
    """Alíquotas nominais (%) do ano e os dados da fonte. O cliente.json pode sobrescrever o arquivo geral."""
    tabela = ler_json(arq_aliquotas).get("por_ano", {})
    aliq = dict(tabela.get(str(ano)) or {})
    aliq.update((cliente.get("aliquotas") or {}).get(str(ano)) or {})
    faltando = [k for k in ("cbs", "ibsEstadual", "ibsMunicipal") if aliq.get(k) in (None, "")]
    if faltando:
        erro(
            f"para fato gerador em {ano} a API exige alíquotas nominais e faltam {', '.join(faltando)} "
            f"({aliq.get('fonte') or 'sem fonte'}). Atualize o ano {ano} em {arq_aliquotas} a partir de fonte oficial."
        )
    consultado = aliq.get("consultado_em", "")
    try:
        idade = (datetime.now().date() - datetime.fromisoformat(consultado).date()).days
    except ValueError:
        idade = None
    if idade is None or idade > DIAS_VALIDADE_CONSULTA:
        print(f"AVISO: alíquotas de {ano} consultadas em {consultado or '?'}: confira a fonte oficial antes de usar o resultado.")
    valores = {k: Decimal(str(aliq[k])) for k in ("cbs", "ibsEstadual", "ibsMunicipal")}
    fonte = {
        "status_aliquotas": aliq.get("status", ""), "fonte_aliquotas": aliq.get("fonte", ""),
        "link_fonte": aliq.get("link", ""), "consultado_em": consultado,
    }
    return valores, fonte


def chamar_api(api, corpo):
    dados = json.dumps(corpo, default=str, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{api}/observabilidade/regime-geral", data=dados, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r), dict(r.headers)
    except urllib.error.HTTPError as e:
        erro(f"a API respondeu {e.code}: {e.read().decode('utf-8', 'replace')[:2000]}")
    except urllib.error.URLError as e:
        erro(f"não consegui falar com a API em {api} ({e.reason}). Rode planejamento/subir-calculadora.sh")


def g(d, *caminho, padrao=""):
    for chave in caminho:
        if not isinstance(d, dict) or chave not in d:
            return padrao
        d = d[chave]
    return d


def dec(texto):
    try:
        return Decimal(str(texto)) if texto not in ("", None) else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def linhas_itens(resposta, descricoes):
    for obj in resposta.get("objetos", []):
        ibscbs = g(obj, "tribCalc", "IBSCBS", padrao={})
        grupo = ibscbs.get("gIBSCBS", {})
        erros = "; ".join(f"{e.get('code')}: {e.get('detail')}" for e in obj.get("erros", []))
        yield {
            "item": obj.get("nObj"),
            "descricao": descricoes.get(obj.get("nObj"), ""),
            "estado": obj.get("estadoItem"),
            "cst": ibscbs.get("CST", ""),
            "cClassTrib": ibscbs.get("cClassTrib", ""),
            "base": g(grupo, "vBC"),
            "pCBS": g(grupo, "gCBS", "pCBS"),
            "redCBS%": g(grupo, "gCBS", "gRed", "pRedAliq"),
            "efetCBS%": g(grupo, "gCBS", "gRed", "pAliqEfet") or g(grupo, "gCBS", "pCBS"),
            "vCBS": g(grupo, "gCBS", "vCBS"),
            "pIBSUF": g(grupo, "gIBSUF", "pIBSUF"),
            "efetIBSUF%": g(grupo, "gIBSUF", "gRed", "pAliqEfet") or g(grupo, "gIBSUF", "pIBSUF"),
            "vIBSUF": g(grupo, "gIBSUF", "vIBSUF"),
            "pIBSMun": g(grupo, "gIBSMun", "pIBSMun"),
            "efetIBSMun%": g(grupo, "gIBSMun", "gRed", "pAliqEfet") or g(grupo, "gIBSMun", "pIBSMun"),
            "vIBSMun": g(grupo, "gIBSMun", "vIBSMun"),
            "vIBS": g(grupo, "vIBS"),
            "vIS": g(obj, "tribCalc", "IS", "vIS"),
            "erros": erros,
        }


def aliq_txt(resposta, grupo, campo):
    """Alíquota nominal usada no primeiro item calculado (todas são iguais no cenário)."""
    for obj in resposta.get("objetos", []):
        v = g(obj, "tribCalc", "IBSCBS", "gIBSCBS", grupo, campo)
        if v:
            return v
    return ""


COLUNAS_TEXTO = {"status_aliquotas", "fonte_aliquotas", "link_fonte", "consultado_em", "descricao", "erros", "cst", "cClassTrib", "estado", "cenario", "dhFatoGerador",
                 "simulado", "versao_api", "versao_banco"}


def formato_br(coluna, valor):
    """Números com vírgula decimal, para abrir direto no Excel em português."""
    if coluna in COLUNAS_TEXTO or valor in ("", None):
        return valor
    try:
        Decimal(str(valor))
    except InvalidOperation:
        return valor
    return str(valor).replace(".", ",")


def gravar_csv(caminho, linhas):
    if not linhas:
        return
    with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]), delimiter=";")
        w.writeheader()
        for l in linhas:
            w.writerow({k: formato_br(k, v) for k, v in l.items()})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pasta_cliente", type=Path)
    p.add_argument("--aliquotas", type=Path, default=AQUI / "aliquotas.json",
                   help="arquivo de alíquotas nominais por ano (padrão: planejamento/aliquotas.json)")
    p.add_argument("--api", default=API_PADRAO)
    p.add_argument("--cenario", help="roda só o cenário com este nome")
    a = p.parse_args()

    pasta = a.pasta_cliente.resolve()
    cliente = ler_json(pasta / "cliente.json")
    for campo in ("uf", "municipio", "cenarios"):
        if not cliente.get(campo):
            erro(f"cliente.json sem o campo '{campo}'")
    itens_base, descricoes = ler_itens(pasta)

    cenarios = [c for c in cliente["cenarios"] if not a.cenario or c["nome"] == a.cenario]
    for cen in cenarios:  # confere as alíquotas de todos os anos antes de chamar a API
        ano = datetime.fromisoformat(cen["dhFatoGerador"]).year
        if ano >= 2027:
            aliquotas_do_ano(ano, cliente, a.aliquotas)

    resumo = []
    for cen in cenarios:
        nome = cen["nome"]
        dh = cen["dhFatoGerador"]
        ano = datetime.fromisoformat(dh).year
        itens = json.loads(json.dumps(itens_base, default=str))
        fonte = {"status_aliquotas": "banco da calculadora (2026)", "fonte_aliquotas": "", "link_fonte": "", "consultado_em": ""}
        if ano >= 2027:
            aliq, fonte = aliquotas_do_ano(ano, cliente, a.aliquotas)
            for i in itens:
                i.setdefault("aliquotasNominais", {}).update({k: str(v) for k, v in aliq.items()})
        else:  # antes de 2027 a API proíbe alíquotas informadas
            for i in itens:
                i.pop("aliquotasNominais", None)
        corpo = {
            "id": f"{pasta.name}-{nome}"[:50], "versao": "1.0.0", "dhFatoGerador": dh,
            "municipio": int(cliente["municipio"]), "uf": cliente["uf"], "itens": itens,
        }
        resposta, cab = chamar_api(a.api, corpo)

        saida = pasta / "resultados" / nome
        saida.mkdir(parents=True, exist_ok=True)
        (saida / "requisicao.json").write_text(json.dumps(corpo, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        (saida / "resposta.json").write_text(json.dumps(resposta, indent=2, ensure_ascii=False), encoding="utf-8")
        linhas = list(linhas_itens(resposta, descricoes))
        gravar_csv(saida / "itens.csv", linhas)

        tot = g(resposta, "total", "tribCalc", "IBSCBSTot", padrao={})
        base, vcbs, vibs = dec(tot.get("vBCIBSCBS")), dec(g(tot, "gCBS", "vCBS")), dec(g(tot, "gIBS", "vIBS"))
        estados = [l["estado"] for l in linhas]
        resumo.append({
            "cenario": nome, "dhFatoGerador": dh,
            "itens_ok": sum(e in ("CALCULADO", "CALCULO_SIMULADO") for e in estados),
            "itens_com_erro": sum(e not in ("CALCULADO", "CALCULO_SIMULADO") for e in estados),
            "base": base, "vCBS": vcbs, "vIBS": vibs, "vIS": dec(g(resposta, "total", "tribCalc", "ISTot", "vIS")),
            "total_CBS_IBS": vcbs + vibs,
            "carga_%_sobre_base": ((vcbs + vibs) / base * 100).quantize(Decimal("0.01")) if base else "",
            "pCBS": aliq_txt(resposta, "gCBS", "pCBS"), "pIBSUF": aliq_txt(resposta, "gIBSUF", "pIBSUF"),
            "pIBSMun": aliq_txt(resposta, "gIBSMun", "pIBSMun"),
            **fonte,
            "simulado": "sim" if "x-warning-dados-simulados" in {k.lower() for k in cab} else "não",
            "versao_api": cab.get("X-CALC-APP-VERSION", ""), "versao_banco": cab.get("X-CALC-DB-VERSION", ""),
        })
        print(f"[{nome}] base {base} | CBS {vcbs} | IBS {vibs} | itens com erro: {resumo[-1]['itens_com_erro']}")
        for l in linhas:
            if l["erros"]:
                print(f"   item {l['item']}: {l['erros']}")

    if not resumo:
        erro("nenhum cenário rodado")
    gravar_csv(pasta / "resultados" / "resumo.csv", resumo)
    print(f"Resultados em {pasta / 'resultados'}")
    print("Atenção: banco do pacote offline com vigências antecipadas para teste. Use como simulação.")


if __name__ == "__main__":
    main()
