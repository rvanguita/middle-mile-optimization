-- Os trechos em ordem do frete gasto com espaço vazio, com a parte acumulada (curva de Pareto).

create or replace table fluxos_ruins as
select
    row_number() over ordem as posicao,
    origem,
    destino,
    km,
    viagens_por_semana,
    t_por_semana,
    ocupacao,
    frete_por_t,
    frete_do_vazio_por_semana,
    sum(frete_do_vazio_por_semana) over ordem / sum(frete_do_vazio_por_semana) over () as acumulado,
    rank() over (partition by origem order by frete_do_vazio_por_semana desc) as posicao_no_cd
from matriz_od
window ordem as (order by frete_do_vazio_por_semana desc, origem, destino)
order by posicao;
