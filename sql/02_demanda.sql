-- Toneladas por semana de cada loja e família: é a demanda que os modelos usam.

create or replace table demanda_media as
select
    loja,
    familia,
    sum(peso_t) / any_value(p.semanas) as t_por_semana,
    count(*) as pedidos
from pedidos
cross join parametros p
group by loja, familia
order by loja, familia;
