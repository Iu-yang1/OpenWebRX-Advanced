"""Release the native Squelch power-writer reference after its runner stops."""
from pathlib import Path

from csdr_exec import replace


def port(source: Path):
    path = source / "src/squelch.cpp"
    replace(path, "static PyType_Slot SquelchSlots[] = {", """static void Squelch_finalize(PyObject* object) {
    auto self = reinterpret_cast<Squelch*>(object);
    // The base finalizer joins the runner before deleting the C++ module.
    // reportPower must not access a released writer during that join.
    ModuleType->tp_finalize(object);
    Py_CLEAR(self->powerWriter);
}

static PyType_Slot SquelchSlots[] = {
    {Py_tp_finalize, (void*) Squelch_finalize},""")


if __name__ == "__main__":
    import sys
    port(Path(sys.argv[1]))
