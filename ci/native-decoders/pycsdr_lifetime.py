"""Explicit lifetime management for native PyCSDR modules and buffers."""
from pathlib import Path

from csdr_exec import replace


def port(source: Path):
    port_bindings(source)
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


def nullable_binding(path, role):
    # O! rejected None even though the setter explicitly implemented detachment.
    variable = role.lower()
    replace(path, f'    {role}* {variable};', f'    PyObject* object = nullptr;')
    replace(path, f'    if (!PyArg_ParseTupleAndKeywords(args, kwds, "O!", kwlist, {role}Type, &{variable})) {{\n        return NULL;\n    }}',
        f'''    if (!PyArg_ParseTupleAndKeywords(args, kwds, "O", kwlist, &object)) {{
        return NULL;
    }}
    if (object != Py_None && !PyObject_TypeCheck(object, {role}Type)) {{
        PyErr_SetString(PyExc_TypeError, "expected {role} or None");
        return NULL;
    }}
    auto {variable} = reinterpret_cast<{role}*>(object);''')


def port_bindings(source):
    nullable_binding(source / "src/sink.cpp", "Reader")
    nullable_binding(source / "src/source.cpp", "Writer")
    module = source / "src/module.cpp"
    for kind, role in (("Sink", "Reader"), ("Source", "Writer")):
        replace(module, f'    if ({kind}_set{role}(({kind}*) self, args, kwds) == NULL) {{\n        return NULL;\n    }}',
            f'    PyObject* result = {kind}_set{role}(({kind}*) self, args, kwds);\n    if (result == NULL) return NULL;\n    Py_DECREF(result);')
    replace(module, 'static PyObject* Module_getOutputFormat(Module* self) {', '''// Retiring a graph must release its ring references even when Python still
// holds a wrapper. Keep stop() semantics for temporarily paused native modules.
static PyObject* Module_releaseBindings(Module* self) {
    stopRunner(self);
    if (self->module == nullptr) Py_RETURN_NONE;
    PyObject* args = PyTuple_Pack(1, Py_None);
    if (args == nullptr) return nullptr;
    PyObject* result = Sink_setReader(self, args, nullptr);
    if (result != nullptr) {
        Py_DECREF(result);
        result = Source_setWriter(self, args, nullptr);
    }
    Py_DECREF(args);
    return result;
}

static PyObject* Module_getOutputFormat(Module* self) {''')
    replace(module, '    {"getOutputFormat", (PyCFunction) Module_getOutputFormat, METH_NOARGS,',
        '    {"releaseBindings", (PyCFunction) Module_releaseBindings, METH_NOARGS,\n     "stop processing and detach reader/writer references"},\n    {"getOutputFormat", (PyCFunction) Module_getOutputFormat, METH_NOARGS,')


if __name__ == "__main__":
    import sys
    port(Path(sys.argv[1]))
