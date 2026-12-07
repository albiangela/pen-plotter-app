"""Build a Windows setup ZIP from application files only (no photos or jobs)."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
FILES = (
    'Install Photo Ink.bat', 'Open Photo Ink.bat', 'install-windows.ps1',
    'check_install.py', 'WINDOWS.md', 'README.md', 'GUIDE.md', 'ACKNOWLEDGMENTS.md',
    'requirements.txt', 'requirements-axidraw.txt', 'studio_server.py',
    'axidraw_job.py', 'plot_timing.py', 'photoplot.py', 'photo_explorer.py',
    'photo-plotters.ipynb', 'docs/PLOTTER_WORKFLOW.md', 'docs/GITHUB_PAGES.md',
    'web/README.md',
)


def build(destination=None):
    destination = Path(destination) if destination else ROOT / 'dist' / 'pen-plotter-app-windows.zip'
    destination.parent.mkdir(parents=True, exist_ok=True)
    files = [ROOT / name for name in FILES]
    files += sorted(path for path in (ROOT / 'web' / 'dist').rglob('*')
                    if path.is_file() and '__pycache__' not in path.parts
                    and path.suffix in {'.html', '.css', '.js', '.json', '.py'})
    with ZipFile(destination, 'w', compression=ZIP_DEFLATED) as archive:
        for path in files:
            content = path.read_bytes()
            if path.suffix in {'.bat', '.ps1'}:
                content = content.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
            archive.writestr('pen-plotter-app/' + path.relative_to(ROOT).as_posix(), content)
    print(f'Created {destination} ({destination.stat().st_size:,} bytes)')
    return destination


if __name__ == '__main__':
    build()
