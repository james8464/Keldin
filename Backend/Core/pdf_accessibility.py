# Attach page-level reading-order structure without changing PDF geometry.

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from Backend.Core import pdf as pdf_engine
from Backend.Core.temporary_cleanup import remove_failed_temporary


# Attach a deterministic page-level structure tree and marked content.
#
# Each page is one ordered ``Sect`` element associated with an MCID. This
# preserves the renderer's deliberate content-stream order for assistive
# technology while leaving page geometry untouched.
def add_page_structure_tree(path: Path, *, language: str = "en-GB") -> None:

    path = Path(path)
    descriptor, staged_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tagged",
    )
    os.close(descriptor)
    staged = Path(staged_name)
    try:
        from pypdf import PdfWriter
        from pypdf.generic import (
            ArrayObject,
            BooleanObject,
            DecodedStreamObject,
            DictionaryObject,
            NameObject,
            NumberObject,
            TextStringObject,
        )

        def dictionary(**values):
            return DictionaryObject({NameObject("/" + k): v for k, v in values.items()})

        writer = PdfWriter(clone_from=path)
        try:
            catalog = writer.root_object
            if "/StructTreeRoot" in catalog:
                staged.unlink()
                return
            elements = ArrayObject()
            parents = ArrayObject()
            tree = dictionary(
                Type=NameObject("/StructTreeRoot"),
                K=elements,
                ParentTree=writer._add_object(dictionary(Nums=parents)),
                ParentTreeNextKey=NumberObject(len(writer.pages)),
            )
            root = writer._add_object(tree)
            for index, page in enumerate(writer.pages):
                stream = DecodedStreamObject()
                content = page.get_contents()
                stream.set_data(
                    b"/P <</MCID 0>> BDC\n"
                    + (content.get_data() if content is not None else b"")
                    + b"\nEMC\n"
                )
                page[NameObject("/Contents")] = writer._add_object(
                    stream.flate_encode()
                )
                page[NameObject("/StructParents")] = NumberObject(index)
                page[NameObject("/Tabs")] = NameObject("/S")
                element = writer._add_object(
                    dictionary(
                        Type=NameObject("/StructElem"),
                        S=NameObject("/Sect"),
                        P=root,
                        Pg=page.indirect_reference,
                        K=NumberObject(0),
                    )
                )
                elements.append(element)
                parents.extend([NumberObject(index), ArrayObject([element])])
            catalog[NameObject("/StructTreeRoot")] = root
            catalog[NameObject("/MarkInfo")] = dictionary(Marked=BooleanObject(True))
            catalog[NameObject("/Lang")] = TextStringObject(language)
            writer.write(staged)
        finally:
            writer.close()
        os.replace(staged, path)
    except BaseException as error:
        remove_failed_temporary(staged, error)
        raise


# Return whether a page is linked to marked content in a structure tree.
def has_logical_page_order(
    document: pdf_engine.Document, page: pdf_engine.Page
) -> bool:

    if not _has_structure_tree(document, document.pdf_catalog()):
        return False
    parent_kind, _parent_value = document.xref_get_key(page.xref, "StructParents")
    return parent_kind == "int" and b"/MCID" in page.read_contents()


def _has_structure_tree(document: pdf_engine.Document, catalog: int) -> bool:
    return catalog > 0 and document.xref_get_key(catalog, "StructTreeRoot")[0] == "xref"
