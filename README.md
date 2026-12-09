# Qualidade do Ar em Volta Redonda

Painel com os dados diários das estações fixas de monitoramento do ar do INEA em Volta Redonda (RJ), comparados aos padrões nacionais da **Resolução CONAMA nº 506/2024** e ao padrão final (diretrizes da OMS de 2021).

O site se atualiza sozinho: todo dia às 6h (horário de Brasília) o GitHub Actions busca no INEA os dados do dia anterior, refaz os últimos 30 dias (para incluir as correções que o INEA faz) e publica a nova versão no GitHub Pages.

## Onde está cada coisa

| Caminho | O que é |
|---|---|
| `site/index.html` | O painel (HTML, CSS e JavaScript com d3; o PDF é gerado no navegador com jsPDF) |
| `site/dados/auto.csv` | Estações automáticas: por dia, estação e poluente — média de 24 h (`valor`), maior média de 1 hora (`maximo`) e horário (`hora_max`), maior média móvel de 8 h (`max8h`) e horas medidas (`horas`) |
| `site/dados/semi.csv` | Estações semiautomáticas: resultado de cada coleta de 24 h (MP10, MP2,5 e PTS) |
| `site/dados/ref.json` | Nome, explicação, unidade e padrões CONAMA 506/2024 de cada poluente, por ano |
| `site/dados/atualizado.json` | Último dia com dados e hora da última atualização |
| `coleta/atualizar.py` | Busca os dados no INEA (sistema SIGQAr) e atualiza os arquivos acima |
| `.github/workflows/atualizar.yml` | Agenda diária, gravação dos dados e publicação do site |

## Regras de cálculo

- Dia válido nas automáticas: pelo menos 18 horas medidas.
- Média móvel de 8 h: janelas dentro do mesmo dia com pelo menos 6 horas válidas.
- Comparação com os padrões: MP10, MP2,5, SO2 e PTS pela média de 24 h; NO2 pela maior média de 1 hora do dia; O3 e CO pela maior média móvel de 8 h do dia.
- Etapas: PI-1 em 2024, PI-2 de 2025 a 2032; CO e PTS já no padrão final. A partir de 2033 vale a PI-3, e `site/dados/ref.json` precisa ser atualizado.

## Comandos úteis

Atualizar os dados no seu computador (Python 3.9 ou mais novo, sem bibliotecas extras):

```
python coleta/atualizar.py              # últimos 30 dias
python coleta/atualizar.py --dias 90    # janela maior
python coleta/atualizar.py --desde 2024-01-01   # refaz tudo
```

Ver o site localmente:

```
python -m http.server 8000 --directory site
```

Para rodar a atualização na hora, sem esperar o horário: aba **Actions** → **Atualizar dados e publicar o site** → **Run workflow**.

Se o INEA estiver fora do ar, a atualização falha sem apagar nada, o site continua com os dados anteriores e o GitHub avisa por e-mail. A atualização seguinte recupera os dias que faltaram, desde que não passem de 30.

---

Uma iniciativa do mandato do Vereador Raone Ferreira e do Respira VR, com dados públicos do INEA. Não é uma publicação oficial do INEA nem do CONAMA.
