-- Apache AGE graph for published guide relationships. Patient data never
-- enters the graph. The publish pipeline rebuilds it from guide_edges.
set search_path = ag_catalog, "$user", public;

do $$ begin
  if not exists (select 1 from ag_catalog.ag_graph where name = 'guide_graph') then
    perform ag_catalog.create_graph('guide_graph');
  end if;
end $$;

grant usage on schema ag_catalog to mm_retrieval;
grant select on all tables in schema ag_catalog to mm_retrieval;
grant usage on schema guide_graph to mm_retrieval;
grant select on all tables in schema guide_graph to mm_retrieval;
alter default privileges in schema guide_graph grant select on tables to mm_retrieval;
grant execute on all functions in schema ag_catalog to mm_retrieval;
