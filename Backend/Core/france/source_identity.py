# Bind resumable work to its implementation so a version label alone cannot validate it.

import sys
from hashlib import file_digest, sha256
from pathlib import Path

from Backend.Core.paths import REPO_ROOT


def file_sha256(path: Path) -> str:
    """Hash even large models and PDFs with a bounded read buffer."""
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def implementation_identity() -> str:
    if getattr(sys, "frozen", False):
        files = [Path(sys.executable)]
    else:
        files = sorted((REPO_ROOT / "Backend" / "Core").rglob("*.py"))
    # Hash source bytes, including comments, so even prose edits change this identity.
    files += sorted((REPO_ROOT / "Resources" / "france").rglob("*.json"))
    result = sha256()
    for path in files:
        # Names distinguish identical content moved between modules. Absolute
        # machine-specific roots never enter the identity.
        name = (
            str(path.relative_to(REPO_ROOT))
            if path.is_relative_to(REPO_ROOT)
            else path.name
        )
        result.update(name.encode() + b"\0")
        with path.open("rb") as stream:
            result.update(file_digest(stream, "sha256").digest())
    return result.hexdigest()


def catalogue_identity(digest: str) -> str:
    """Preserve catalogue IDs for reviewed, output-identical migrations.

    A revision outside the exact allowlist retains its own digest and a
    new catalogue ID. Resumable work always uses implementation_identity(),
    which hashes the actual source independently of this migration.
    """
    return _RETAINED_CATALOGUES.get(digest, digest)


_RETAINED_CATALOGUES: dict[str, str] = {
    # database_case_authoring
    "b468079b1cc0fd363a2469bc09c247ba8df2896940d694f71463a519cd859946": "cc385af1b835a01e321fbaf3ce801a368ea928eb5adfc52fe04b5cf4946d9b12",
    # tree_case_authoring
    "6892ccd1d0fd5922c24413f3e3bd5d7b2d1c132bdc07557538050c3a62f57aad": "6a0647571c949cf1b0cc00699edd248b2b6ffc90553d4e2de04b3b3b71809e2b",
    # system_case_authoring
    "451c6696bc5dd54ec830ecc6fe4f4acb2de9d94265d558cae53dc50b37a887e3": "cb14a68f64fb0db3e3182ff6b08bc322da7319350aa374e6b4e7af593da7b7d6",
    # synthesized_authoring
    "03c2a191f72f9b36a77d914a522affa9c1b540442a306237aa2c75ab0e833e25": "f1714e76941027540c7f9ac0286c2d7f8c61be13926387766b2cac2b3960956a",
    # V33 expression question extraction
    "670a0202aff5a6b8fd18993dbddb948c63a9c722d678f907a227d78f2e846ac1": "f1714e76941027540c7f9ac0286c2d7f8c61be13926387766b2cac2b3960956a",
    # V33 shared selection and figure reference validation
    "15301ab5fc235a08cf3bdf1310885125c562f948ac0415e5d7c0cf75cc1a20c3": "f1714e76941027540c7f9ac0286c2d7f8c61be13926387766b2cac2b3960956a",
    # extended_pipeline
    "177bc98bde2ecac915043c05f57f436ca15c1b2ac7c783ec694aed77d15772ae": "d496680e9e2c3e6d06bf12b6371d7583d1a77f2300023dcdb1757a7ef8876334",
    # V34 scheduling question extraction
    "75293767eb9d8c3c6db43174833caca41e6b55e3716af3233fe5880841c7c175": "d496680e9e2c3e6d06bf12b6371d7583d1a77f2300023dcdb1757a7ef8876334",
    # V34 figure reference validation
    "1396c30914d73a4b1fb6b7a95fb2eb0578e103d12bf497a94442ebbf93b9463e": "d496680e9e2c3e6d06bf12b6371d7583d1a77f2300023dcdb1757a7ef8876334",
    # expanded_pipeline
    "4ca0390559ce5eedd15ef4a987124793e55bcbaadbe65687dd8ca62dc9589712": "a5576a27d5902a45490007c04e8d33f4a1ce851907bee2c8effa2b4b2d8ad986",
}
