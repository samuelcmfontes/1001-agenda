# 1001-agenda

Guia de TV e agenda de esportes ao vivo para o app 1001 (Roku).

A cada 3 horas o GitHub Actions roda `gerar.py`, que:

1. baixa a grade de todos os canais da programação pública da Claro (um pedido só);
2. separa o que é esporte com "Ao Vivo" no título e junta o mesmo jogo em canais diferentes;
3. dá o nome do campeonato aos jogos de futebol pela API pública da ESPN;
4. publica `tv.json` no ramo `dados`, sempre com um commit só (sem acumular histórico).

A TV lê: `https://raw.githubusercontent.com/samuelcmfontes/1001-agenda/dados/tv.json`

Rodar à mão: `python gerar.py tv.json` (só biblioteca padrão do Python 3.9+).

Se o robô ficar parado (o GitHub desliga agendamentos de repositórios sem atividade por 60 dias),
abra a aba Actions e clique em "Enable workflow".
