-- Expedição de cada CD contra a capacidade: a média, a pior semana e quantas passaram do limite.

create or replace table gargalos as
with por_semana as (
    select origem, semana, sum(peso_t) as t
    from viagens_medidas
    group by origem, semana
)
select
    s.origem,
    l.capacidade_t,
    avg(s.t) as t_media,
    max(s.t) as t_maxima,
    avg(s.t) / l.capacidade_t as uso_medio,
    max(s.t) / l.capacidade_t as uso_maximo,
    count(*) filter (where s.t > l.capacidade_t) as semanas_acima
from por_semana s
join dim_local l on l.local = s.origem
group by s.origem, l.capacidade_t
order by uso_maximo desc;
