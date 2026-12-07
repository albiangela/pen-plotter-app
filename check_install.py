"""Check dependencies and serve a temporary studio without opening a USB device."""
import importlib
import json
from pathlib import Path
import tempfile
import threading
from urllib.request import build_opener, ProxyHandler

from axidraw_job import official_driver
from studio_server import Studio, StudioServer


def main():
    for module in ('numpy', 'scipy', 'PIL', 'matplotlib', 'ipywidgets', 'ipykernel',
                   'pyaxidraw.axidraw', 'plotink.ebb_serial'):
        importlib.import_module(module)
    official_driver()  # Construct only; no connection or plotting operation.
    with tempfile.TemporaryDirectory(prefix='photo-ink-check-') as directory:
        studio = Studio(Path(directory), devices=lambda: dict(driver=True, ports=[]))
        with StudioServer(0, studio) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                browser = build_opener(ProxyHandler({}))
                address = f'http://127.0.0.1:{server.server_port}'
                with browser.open(address + '/', timeout=10) as response:
                    if b'name="photo-ink-local"' not in response.read():
                        raise RuntimeError('The local studio page did not load correctly.')
                with browser.open(address + '/api/state', timeout=10) as response:
                    state = json.load(response)
                    if not state.get('token') or state.get('busy') is not False:
                        raise RuntimeError('The local studio API did not initialize correctly.')
            finally:
                server.shutdown()
                worker.join()
    print('Dependencies and local studio checked successfully. No hardware was operated.')


if __name__ == '__main__':
    main()
