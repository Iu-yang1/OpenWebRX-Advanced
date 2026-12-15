"""Explicit lifetime management for native PyCSDR modules and buffers."""
from pathlib import Path

from csdr_exec import replace
from agc_native import port_pycsdr as port_native_agc


def port(source: Path):
    port_bindings(source)
    port_native_agc(source, replace)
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


def split_binding(source, kind, role, format_name):
    # Preserve the public typed setter ABI. Only the stopped module's private
    # detachment path may pass None; a live standalone TcpSource must not.
    path = source / f"src/{kind.lower()}.cpp"
    header = source / f"src/{kind.lower()}.hpp"
    variable = role.lower()
    signature = f"PyObject* {kind}_set{role}({kind}* self, PyObject* args, PyObject* kwds)"
    parsing = f'''{signature} {{
    {role}* {variable};

    static char* kwlist[] = {{(char*) "{variable}", NULL}};
    if (!PyArg_ParseTupleAndKeywords(args, kwds, "O!", kwlist, {role}Type, &{variable})) {{
        return NULL;
    }}'''
    replace(path, parsing, f"static PyObject* {kind}_bind{role}({kind}* self, {role}* {variable}) {{")
    getter = f"static PyObject* {kind}_get{format_name}Format({kind}* self) {{"
    replace(path, getter, f'''{parsing}
    return {kind}_bind{role}(self, {variable});
}}

PyObject* {kind}_detach{role}({kind}* self) {{
    return {kind}_bind{role}(self, reinterpret_cast<{role}*>(Py_None));
}}

{getter}''')
    replace(header, signature + ";",
            signature + f";\nPyObject* {kind}_detach{role}({kind}* self);")


def port_bindings(source):
    split_binding(source, "Sink", "Reader", "Input")
    split_binding(source, "Source", "Writer", "Output")
    module = source / "src/module.cpp"
    for kind, role in (("Sink", "Reader"), ("Source", "Writer")):
        replace(module, f'    if ({kind}_set{role}(({kind}*) self, args, kwds) == NULL) {{\n        return NULL;\n    }}',
            f'    PyObject* result = {kind}_set{role}(({kind}*) self, args, kwds);\n    if (result == NULL) return NULL;\n    Py_DECREF(result);')
    replace(module, 'static PyObject* Module_getOutputFormat(Module* self) {', '''// Retiring a graph must release its ring references even when Python still
// holds a wrapper. Keep stop() semantics for temporarily paused native modules.
static PyObject* Module_releaseBindings(Module* self) {
    stopRunner(self);
    if (self->module == nullptr) Py_RETURN_NONE;
    PyObject* result = Sink_detachReader(self);
    if (result == nullptr) return nullptr;
    Py_DECREF(result);
    return Source_detachWriter(self);
}

static PyObject* Module_getOutputFormat(Module* self) {''')
    replace(module, '    {"getOutputFormat", (PyCFunction) Module_getOutputFormat, METH_NOARGS,',
        '    {"releaseBindings", (PyCFunction) Module_releaseBindings, METH_NOARGS,\n     "stop processing and detach reader/writer references"},\n    {"getOutputFormat", (PyCFunction) Module_getOutputFormat, METH_NOARGS,')


if __name__ == "__main__":
    import sys
    port(Path(sys.argv[1]))
