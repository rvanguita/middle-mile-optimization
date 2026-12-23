-- Limpa pedidos, viagens e remessas. Tudo o que foi corrigido ou separado fica em `ocorrencias`.

-- O mesmo nome escrito de vários jeitos vira a mesma chave.
create or replace macro chave(texto) as
    trim(regexp_replace(lower(strip_accents(texto)), '[^a-z0-9]+', '_', 'g'), '_');

create or replace table pedidos as
with lojas as (
    select local, chave(nome) as nome from dim_local where papel = 'loja'
)
select
    p.pedido_id,
    coalesce(codigo.local, nome.local) as loja,
    p.familia,
    p.unidades,
    p.unidades * f.peso_t as peso_t,
    p.unidades * f.volume_m3 as volume_m3,
    p.criado_em,
    p.prometido_em
from bruto_pedidos p
join dim_familia f using (familia)
left join lojas codigo on codigo.local = p.loja
left join lojas nome on nome.nome = chave(p.loja);

create or replace table viagens as
select
    v.viagem_id,
    v.origem,
    v.destino,
    v.veiculo,
    least(v.saida_em, v.chegada_em) as saida_em,
    greatest(v.saida_em, v.chegada_em) as chegada_em,
    v.km,
    -- Frete zerado é refeito pela tabela: ida, volta vazia (se houve) e parte fixa.
    case
        when v.frete_rs > 0 then v.frete_rs
        else (t.ccd * v.km * (1 + p.fator_retorno * v.volta_vazia::int) + t.cc)
             * (1 + p.agio_avulsa * v.avulsa::int)
    end as frete_rs,
    v.volta_vazia,
    v.avulsa
from bruto_viagens v
join dim_veiculo t using (veiculo)
cross join parametros p;

create or replace table remessas as
with uma_de_cada as (
    select *
    from bruto_remessas
    qualify row_number() over (partition by remessa_id order by registrado_em) = 1
)
select
    r.remessa_id,
    r.viagem_id,
    r.pedido_id,
    r.unidades,
    -- Peso dezenas de vezes acima do possível para a quantidade está em quilos.
    case when r.peso_t > 50 * r.unidades * f.peso_t then r.peso_t / 1000 else r.peso_t end as peso_t,
    coalesce(r.volume_m3, r.unidades * f.volume_m3) as volume_m3
from uma_de_cada r
join bruto_pedidos p using (pedido_id)
join dim_familia f using (familia)
semi join bruto_viagens v on v.viagem_id = r.viagem_id;

create or replace table ocorrencias as
select 'remessas' as tabela, remessa_id as registro, 'remessa_duplicada' as erro, 'fica o primeiro registro' as acao
from bruto_remessas
group by remessa_id
having count(*) > 1
union all
select 'remessas', r.remessa_id, 'peso_em_quilos', 'dividido por 1000'
from bruto_remessas r
join bruto_pedidos p using (pedido_id)
join dim_familia f using (familia)
where r.peso_t > 50 * r.unidades * f.peso_t
union all
select 'remessas', remessa_id, 'volume_ausente', 'quantidade × volume da unidade'
from bruto_remessas
where volume_m3 is null
union all
select 'remessas', r.remessa_id, 'remessa_sem_viagem', 'fora da análise de viagens'
from bruto_remessas r
anti join bruto_viagens v on v.viagem_id = r.viagem_id
union all
select 'pedidos', pedido_id, 'loja_pelo_nome', 'trocado pelo código'
from bruto_pedidos
anti join dim_local on dim_local.local = bruto_pedidos.loja
union all
select 'viagens', viagem_id, 'datas_trocadas', 'saída e chegada invertidas'
from bruto_viagens
where chegada_em < saida_em
union all
select 'viagens', viagem_id, 'frete_zerado', 'refeito pela tabela de frete'
from bruto_viagens
where frete_rs <= 0;
