# -*- coding: utf-8 -*-
"""
ASPLOT CENTER - Sprint 9: validacion de nombres y apellidos.

Regla: solo letras (con acentos y ñ), espacios, apostrofo y guion.
Se rechazan numeros, signos y nombres de una sola letra.
"""

import re
import unicodedata

PATRON_NOMBRE = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’\- ]+$")


def _sin_acentos(texto):
    normal = unicodedata.normalize('NFD', texto)
    return ''.join(c for c in normal if unicodedata.category(c) != 'Mn')


def validar_nombre(valor, etiqueta='El nombre', obligatorio=True,
                   minimo=2, maximo=50):
    """
    Devuelve (ok, valor_limpio, error). Normaliza espacios repetidos.
    """
    limpio = re.sub(r'\s+', ' ', (valor or '').strip())

    if not limpio:
        if obligatorio:
            return False, '', '%s es obligatorio.' % etiqueta
        return True, '', None

    if len(limpio) > maximo:
        return False, limpio, ('%s no puede superar %d caracteres.'
                               % (etiqueta, maximo))

    if len(limpio) < minimo:
        return False, limpio, ('%s debe tener al menos %d letras.'
                               % (etiqueta, minimo))

    if any(c.isdigit() for c in limpio):
        return False, limpio, ('%s solo puede contener letras y espacios; '
                               'no se permiten números.' % etiqueta)

    if not PATRON_NOMBRE.match(limpio):
        return False, limpio, ('%s solo puede contener letras, espacios, '
                               'apóstrofos o guiones.' % etiqueta)

    if len(_sin_acentos(limpio).replace(' ', '').replace('-', '')) < minimo:
        return False, limpio, ('%s debe tener al menos %d letras.'
                               % (etiqueta, minimo))

    return True, limpio, None
