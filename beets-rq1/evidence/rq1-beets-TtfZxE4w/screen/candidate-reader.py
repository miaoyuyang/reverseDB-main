def read_without_private_flex(self, model_cls, query=None, sort=None, limit=None):
    """Fetch the objects of type `model_cls` matching the given
    query. The query may be given as a string, string sequence, a
    Query object, or None (to fetch everything). `sort` is an
    `Sort` object.
    """
    query = query or TrueQuery()
    sort = sort or NullSort()
    where, subvals = query.clause()
    order_by = sort.order_clause()
    sql_limit = flex_limit = None
    if limit is not None:
        if sort.field_names - model_cls.all_db_fields:
            flex_limit = limit
        else:
            sql_limit = limit
    table = model_cls._table
    _from = table
    if query.field_names & model_cls.other_db_fields:
        _from += f' {model_cls.relation_join}'
    sql = f'SELECT {table}.* FROM ({_from}) WHERE {where or 1} GROUP BY {table}.id '
    if order_by:
        select = f'{table}.* FROM ({sql}) {table}'
        if (sort.field_names & model_cls.other_db_fields) - model_cls._getters().keys():
            select += f' {model_cls.relation_join}'
        sql = f'SELECT {select} ORDER BY {order_by} '
    if sql_limit is not None:
        sql += f'LIMIT {sql_limit}'
    flex_sql = f'SELECT * FROM {model_cls._flex_table} WHERE entity_id IN (SELECT id FROM ({sql}))'
    with self.transaction() as tx:
        rows = tx.query(sql, subvals)
        flex_rows = []
    return Results(model_cls, rows, self, flex_rows, None if where else query, sort if sort.is_slow() else None, flex_limit)
