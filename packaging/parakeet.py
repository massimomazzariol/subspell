"""Build runtime/parakeet.dll, the library that runs the NVIDIA models, from its public source.

usage: .venv\\Scripts\\python.exe packaging\\parakeet.py
Needs git, Visual Studio with C++ and CMake, and the Vulkan SDK. Afterwards put the printed hash into desktop/engine.py.
"""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE, COMMIT = "https://github.com/massimomazzariol/parakeet.cpp", "05fe6a582f0f5f18c4b60689cab5406c64eaf525"
WORK, RESULT = ROOT / ".cache/parakeet", ROOT / "runtime/parakeet.dll"
CONFIG = "RelWithDebInfo"
VSWHERE = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
# AVX2 for every PC, instead of whatever the processor of this one can do.
OPTIONS = dict(BUILD_SHARED_LIBS="OFF", PARAKEET_SHARED="ON", PARAKEET_GGML_VULKAN="ON", PARAKEET_VERSION=COMMIT[:8], PARAKEET_BUILD_CLI="OFF", PARAKEET_BUILD_SERVER="OFF",
               PARAKEET_BUILD_TESTS="OFF", PARAKEET_WITH_CED="OFF", PARAKEET_WITH_VOICEDETECT="OFF",
               GGML_NATIVE="OFF", GGML_AVX="ON", GGML_AVX2="ON", GGML_BMI2="OFF", GGML_CCACHE="OFF")


def run(*command, **options):
    return subprocess.run([str(part) for part in command], check=True, **options)


def studio():
    """The newest Visual Studio on this computer, wherever it is."""
    return Path(run(VSWHERE, "-latest", "-products", "*", "-property", "installationPath", capture_output=True, text=True).stdout.strip())


def main():
    git = shutil.which("git")
    if not (WORK / ".git").exists():
        # Without line-ending changes: the build applies patches with a shell script.
        run(git, "clone", "-c", "core.autocrlf=false", "--filter=blob:none", "--no-checkout", SOURCE, WORK)
    run(git, "-C", WORK, "checkout", "--quiet", COMMIT)
    run(git, "-C", WORK, "-c", "core.autocrlf=false", "submodule", "update", "--init", "--depth", "1", "third_party/ggml")
    cmake = studio() / "Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe"
    # The library must not carry the paths of this computer: cut them from the error messages and from the debug file name.
    clean = os.environ | {"CL": f"/d1trimfile:{WORK}\\", "LINK": "/PDBALTPATH:%_PDB%"}
    bash = Path(git).parents[1] / "bin/bash.exe"  # not the bash of WSL
    run(cmake, "-S", WORK, "-B", WORK / "build", f"-DBASH_EXECUTABLE={bash}", *(f"-D{name}={value}" for name, value in OPTIONS.items()), env=clean)
    run(cmake, "--build", WORK / "build", "--config", CONFIG, "--target", "parakeet", "--parallel", env=clean)
    built = next((WORK / "build").rglob(f"{CONFIG}/parakeet.dll"))
    if str(ROOT.anchor + ROOT.parts[1]).encode() in built.read_bytes():
        raise SystemExit("The library still contains paths of this computer")
    RESULT.parent.mkdir(exist_ok=True)
    shutil.copyfile(built, RESULT)
    print(RESULT, hashlib.sha256(RESULT.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
