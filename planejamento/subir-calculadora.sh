#!/usr/bin/env bash
# Sobe a Calculadora de Tributos oficial (pacote offline RFB/Serpro) em Docker.
#
# Uso:
#   ./planejamento/subir-calculadora.sh [caminho/para/calculadora.zip | calculadora.tar.gz]
#
# Sem argumento, procura nesta ordem:
#   $CALCULADORA_ZIP, /mnt/project-files/calculadora.zip, ~/Calculadora/calculadora.zip,
#   ~/Calculadora/calculadora.tar.gz
#
# Portas (pode trocar por variável de ambiente):
#   PORTA_UI=8088 (interface web)  8080 Regime Geral  8081 Split Payment  8082 Simples Nacional
set -euo pipefail

IMAGEM=calculadora-image
CONTAINER=calculadora-container
PORTA_UI=${PORTA_UI:-8088}
API=http://localhost:8080/api/calculadora

erro() { echo "ERRO: $*" >&2; exit 1; }
DIR_PACOTE=""   # pasta temporária própria (não usar $TMP: o ambiente já define TMP=/tmp)

command -v docker >/dev/null || erro "Docker não encontrado. No Mac, instale o Docker Desktop (com Rosetta ligado)."

if ! docker info >/dev/null 2>&1; then
  # Em container Linux sem serviço ativo (ex.: ambiente de nuvem do Claude), tenta subir o daemon.
  if command -v dockerd >/dev/null && [ "$(id -u)" = "0" ]; then
    echo "Iniciando o serviço do Docker..."
    nohup dockerd >/tmp/dockerd.log 2>&1 &
    for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
  fi
  docker info >/dev/null 2>&1 || erro "O Docker não está rodando. Abra o Docker Desktop e tente de novo."
fi

# 1) Importa a imagem, se ainda não existir
if ! docker image inspect "$IMAGEM" >/dev/null 2>&1; then
  ORIGEM=${1:-${CALCULADORA_ZIP:-}}
  if [ -z "$ORIGEM" ]; then
    for c in /mnt/project-files/calculadora.zip "$HOME/Calculadora/calculadora.zip" "$HOME/Calculadora/calculadora.tar.gz"; do
      [ -f "$c" ] && ORIGEM=$c && break
    done
  fi
  [ -n "$ORIGEM" ] && [ -f "$ORIGEM" ] || erro "Pacote da calculadora não encontrado. Informe o caminho do calculadora.zip."

  TAR=$ORIGEM
  if [[ "$ORIGEM" == *.zip ]]; then
    DIR_PACOTE=$(mktemp -d)
    echo "Extraindo calculadora.tar.gz de $ORIGEM ..."
    unzip -q -o "$ORIGEM" calculadora.tar.gz versoes.txt -d "$DIR_PACOTE"
    TAR=$DIR_PACOTE/calculadora.tar.gz
    sed -n '1,4p' "$DIR_PACOTE/versoes.txt" || true
  fi
  echo "Importando a imagem (leva alguns minutos na primeira vez)..."
  docker import "$TAR" "$IMAGEM" >/dev/null
  if [ -n "$DIR_PACOTE" ]; then rm -rf "$DIR_PACOTE"; fi
fi

# 2) Cria ou reinicia o container
if docker container inspect "$CONTAINER" >/dev/null 2>&1; then
  docker start "$CONTAINER" >/dev/null
else
  docker run -d --restart unless-stopped --platform linux/amd64 \
    -p 8080:8080 -p 8081:8081 -p 8082:8082 -p "$PORTA_UI":80 \
    -w /calculadora --name "$CONTAINER" "$IMAGEM" bash start.sh >/dev/null
fi

# 3) Aguarda a API responder
echo -n "Aguardando a API"
for _ in $(seq 1 90); do
  if curl -sf "$API/dados-abertos/versao" >/tmp/calculadora-versao.json 2>/dev/null; then
    echo
    echo "Calculadora no ar. Versão: $(cat /tmp/calculadora-versao.json)"
    echo "Interface:  http://localhost:$PORTA_UI"
    echo "API:        $API  (Swagger: http://localhost:8080/api/swagger-ui.html)"
    echo "Atenção: o banco do pacote offline tem vigências antecipadas para teste. Resultado = simulação."
    exit 0
  fi
  echo -n "."; sleep 2
done
echo
erro "A API não respondeu em 3 minutos. Veja os logs: docker logs $CONTAINER"
