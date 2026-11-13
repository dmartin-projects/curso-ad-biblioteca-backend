"""Módulo 27: el compartimento (core/bulkhead.py)."""

import asyncio

import pytest

from core.bulkhead import Compartimento, CompartimentoLleno


@pytest.mark.asyncio
async def test_lleno_falla_al_momento_y_al_liberarse_vuelve_a_admitir():
    compartimento = Compartimento("lento", 1)
    soltar = asyncio.Event()

    async def lenta():
        await soltar.wait()
        return "ok"

    primera = asyncio.create_task(compartimento.llamar(lenta()))
    await asyncio.sleep(0)  # que la primera ocupe la plaza
    with pytest.raises(CompartimentoLleno):
        await compartimento.llamar(lenta())  # no espera: falla ya
    soltar.set()
    assert await primera == "ok"
    assert await compartimento.llamar(lenta()) == "ok"  # la plaza vuelve a estar libre
