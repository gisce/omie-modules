# -*- coding: utf-8 -*-
"""Comparacion economica de ofertas OMIE antes de iniciar el SOAP (Py2/Py3).

El control preventivo compara SOLO con la ultima oferta efectiva de una
misma unidad, agente, fecha, sesion y sentido. No calcula el KPI PORAS.
"""
from __future__ import absolute_import

from decimal import Decimal


class OfertaOMIEDuplicada(Exception):
    """La nueva curva coincide con la ultima oferta efectiva (SOAP no iniciado)."""


def _canonico(valor):
    """Comparacion estructural independiente del orden y de 1 frente a 1.0."""
    if isinstance(valor, dict):
        return tuple(sorted((clave, _canonico(dato))
                            for clave, dato in valor.items()))
    if isinstance(valor, (tuple, list)):
        return tuple(_canonico(dato) for dato in valor)
    if isinstance(valor, bool):
        return valor
    try:
        integer_types = (int, long)
    except NameError:
        integer_types = (int,)
    if isinstance(valor, integer_types + (float, Decimal)):
        return Decimal(str(valor))
    return valor


def contenido_poras(mensaje):
    """Firma comparable de lo que se ofrece, sin cabecera ni IDs de transporte.

    La ausencia de bloques NO prueba igualdad: se deja validar al flujo normal
    y a OMIE. Las condiciones complejas del diccionario Oferta se conservan.
    """
    oferta = mensaje.get('Oferta') or {}
    detalle = oferta.get('Detalle') or {}
    bloques = detalle.get('Blq') or []
    if not bloques or not isinstance(bloques, (list, tuple)):
        return None

    contenido = dict(oferta)
    # Estos identificadores cambian por version/mensaje, sin alterar la curva.
    # Comentario no modifica los tramos ni las condiciones complejas.
    for campo in ('IdOferta', 'NumOferta', 'Comentario'):
        contenido.pop(campo, None)
    contenido['Detalle'] = dict(detalle)
    # El orden de las filas ORM no afecta al resultado economico.
    contenido['Detalle']['Blq'] = sorted(
        bloques, key=lambda item: repr(_canonico(item)))
    return _canonico(contenido)
