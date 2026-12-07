import os
import sys
import tempfile
from pathlib import Path

import pytest


def correr_pruebas():
    ruta_proyecto = Path(__file__).parent.parent
    os.chdir(ruta_proyecto)

    # Argumentos para pytest. Si no hay, corre todas las pruebas.
    args = sys.argv[1:]
    if len(args) == 0:
        args = ["tests"]

    codigo = pytest.main(
        [
            # Más detalle
            "-vv",
            # Sin color
            "--color=no",
            # Caché de pytest en una carpeta con permiso de escritura
            "-o",
            f"cache_dir={tempfile.gettempdir()}/.pytest_cache",
        ]
        + args
    )

    print(f">>>>>>>>>> EXIT {codigo} <<<<<<<<<<")


if __name__ == "__main__":
    correr_pruebas()
