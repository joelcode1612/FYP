import psycopg2, psycopg2.extras, json

DSN = dict(host='localhost', port=5432, dbname='Final_Location_Analysis',
           user='postgres', password='123456')


def conn():
    return psycopg2.connect(**DSN)


def q(sql, params=None, one=False):
    cn = conn()
    try:
        cur = cn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql, params if params else None)
        rows = cur.fetchall()
        return (rows[0] if rows else None) if one else rows
    finally:
        cn.close()


def cols(table):
    return [r['column_name'] for r in q(
        "select column_name from information_schema.columns "
        "where table_schema='public' and table_name=%(t)s order by ordinal_position",
        {'t': table})]


def dump(rows):
    return json.dumps(rows, indent=1, default=str)
