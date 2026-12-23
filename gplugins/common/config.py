"""Store configuration."""

__all__ = ["PATH"]

import getpass
import pathlib
import tempfile

home = pathlib.Path.home()
cwd = pathlib.Path.cwd()
cwd_config = cwd / "config.yml"

home_config = home / ".config" / "gplugins.yml"
config_dir = home / ".config"
config_dir.mkdir(exist_ok=True)
module_path = pathlib.Path(__file__).parents[1].absolute()
repo_path = module_path.parent


class Path:
    module = module_path
    repo = repo_path
    results_tidy3d = home / ".tidy3d"
    test_data = repo / "test-data"
    sparameters_repo = test_data / "sp"
    klayout = module_path / "klayout"
    klayout_tech = klayout / "tech.lyt"
    extra = repo / "extra"
    cwd = pathlib.Path.cwd()
    notebooks = repo / "notebooks"
    notebooks_data = notebooks / "data"
    gdslib = home / ".gdsfactory"
    modes = gdslib / "modes"
    sparameters = gdslib / "sp"
    capacitance = gdslib / "capacitance"
    interconnect = gdslib / "interconnect"
    temp = pathlib.Path(tempfile.gettempdir()) / f"gplugins-{getpass.getuser()}"


PATH = Path()

if __name__ == "__main__":
    print(PATH)
