"""Download pinned validators/kubectl into a specified directory, verifying upstream checksums."""
import argparse
import hashlib
import io
from pathlib import Path
import platform
import tarfile
import urllib.request
import zipfile


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def install(folder, kubectl=False, rollouts=False):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    system = {"Windows": "windows", "Linux": "linux"}.get(platform.system())
    if not system or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("Tool installer supports Windows/Linux AMD64 runners.")
    extension = ".exe" if system == "windows" else ""
    tools = [("actionlint", "1.7.12", "rhysd/actionlint"), ("kubeconform", "0.8.0", "yannh/kubeconform")]
    for name, version, repo in tools:
        suffix = "zip" if system == "windows" else "tar.gz"
        filename = f"actionlint_{version}_{system}_amd64.{suffix}" if name == "actionlint" else f"kubeconform-{system}-amd64.{suffix}"
        base = f"https://github.com/{repo}/releases/download/v{version}/"
        checksum_file = f"actionlint_{version}_checksums.txt" if name == "actionlint" else "CHECKSUMS"
        archive = fetch(base + filename)
        digest = hashlib.sha256(archive).hexdigest()
        if not any(line.split() == [digest, filename] for line in fetch(base + checksum_file).decode().splitlines()):
            raise ValueError(f"Checksum verification failed: {filename}")
        target_name = name + extension
        if suffix == "zip":
            with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
                binary = zipped.read(target_name)
        else:
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
                binary = tar.extractfile(target_name).read()
        target = folder / target_name
        target.write_bytes(binary)
        target.chmod(0o755)
    if kubectl:
        url = f"https://dl.k8s.io/release/v1.34.3/bin/{system}/amd64/kubectl{extension}"
        binary = fetch(url)
        if hashlib.sha256(binary).hexdigest() != fetch(url + ".sha256").decode().strip():
            raise ValueError("kubectl checksum mismatch")
        target = folder / ("kubectl" + extension)
        target.write_bytes(binary)
        target.chmod(0o755)
    if rollouts:
        filename = f"kubectl-argo-rollouts-{system}-amd64"
        base = "https://github.com/argoproj/argo-rollouts/releases/download/v1.7.2/"
        binary = fetch(base + filename)
        digest = hashlib.sha256(binary).hexdigest()
        if not any(line.split() == [digest, filename] for line in fetch(base + "argo-rollouts-checksums.txt").decode().splitlines()):
            raise ValueError("Argo Rollouts CLI checksum mismatch")
        target = folder / ("kubectl-argo-rollouts" + extension)
        target.write_bytes(binary)
        target.chmod(0o755)
    print("Pinned tools installed with verified checksums.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--kubectl", action="store_true")
    parser.add_argument("--rollouts", action="store_true", help="Install matching v1.7.2 operator plugin into the same isolated directory")
    args = parser.parse_args()
    install(args.directory, args.kubectl, args.rollouts)
