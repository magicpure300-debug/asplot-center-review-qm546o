# -*- coding: utf-8 -*-
"""
Sprint 9: agrega la columna `activo` a clientes y planos para que las
eliminaciones sean logicas (los registros y el historial se conservan).

SQLite (demo y PC):
    python migracion/010_activo_cliente_plano.py

MySQL (produccion): ejecutar migracion/010_activo_cliente_plano.sql
"""
import os
import sqlite3
import sys


def main():
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ruta = os.path.join(raiz, 'instance', 'asplot_database.db')

    if not os.path.isfile(ruta):
        print('No existe la base SQLite:', ruta)
        print('En MySQL ejecute migracion/010_activo_cliente_plano.sql')
        return 1

    con = sqlite3.connect(ruta)
    for tabla in ('clientes', 'planos'):
        columnas = [fila[1] for fila in con.execute(
            'PRAGMA table_info(%s)' % tabla)]
        if 'activo' in columnas:
            print('%s: ya tiene activo' % tabla)
            continue
        con.execute('ALTER TABLE %s ADD COLUMN activo BOOLEAN NOT NULL '
                    'DEFAULT 1' % tabla)
        print('%s: columna activo agregada' % tabla)
    con.commit()
    con.close()
    print('migracion aplicada')
    return 0


if __name__ == '__main__':
    sys.exit(main())
