-- Cada viagem com a carga que levou, a ocupação e o frete pago por espaço que foi vazio.

create or replace table viagens_medidas as
with cargas as (
    select viagem_id, sum(peso_t) as peso_t, sum(volume_m3) as volume_m3
    from remessas
    group by viagem_id
),
ocupadas as (
    select
        v.*,
        coalesce(c.peso_t, 0) as peso_t,
        coalesce(c.volume_m3, 0) as volume_m3,
        t.carga_t,
        coalesce(c.peso_t, 0) / t.carga_t as uso_peso,
        coalesce(c.volume_m3, 0) / t.volume_m3 as uso_volume
    from viagens v
    join dim_veiculo t using (veiculo)
    left join cargas c using (viagem_id)
)
select
    *,
    greatest(uso_peso, uso_volume) as ocupacao,
    frete_rs * (1 - least(greatest(uso_peso, uso_volume), 1)) as frete_do_vazio,
    datediff('day', p.inicio, saida_em) // 7 as semana
from ocupadas
cross join parametros p;
