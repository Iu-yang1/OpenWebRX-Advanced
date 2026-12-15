"""Native AGC controls without adding data members or virtual methods to libcsdr."""

def port_csdr(source, replace):
    header = source / "include/agc.hpp"
    cpp = source / "src/lib/agc.cpp"
    replace(header, "            void setHangTime(unsigned int hang_time) override;",
            """            void setHangTime(unsigned int hang_time) override;
            void configure(float attack, float decay, unsigned int hang, float ref, float maximum);
            float getGain();""")
    anchor = "namespace Csdr {\n    template class Agc<short>;"
    replace(cpp, anchor, """template <typename T>
void Agc<T>::configure(float attack, float decay, unsigned int hang, float ref, float maximum) {
    std::lock_guard<std::mutex> lock(this->processMutex);
    attack_rate = attack;
    decay_rate = decay;
    hang_time = hang;
    reference = ref;
    max_gain = maximum;
    gain = std::min(gain, max_gain);
    hang_counter = std::min(hang_counter, hang_time);
}

template <typename T>
float Agc<T>::getGain() {
    std::lock_guard<std::mutex> lock(this->processMutex);
    return gain;
}

""" + anchor)
    for name, arg, kind in (
            ("Reference", "reference", "float"), ("Attack", "attack_rate", "float"),
            ("Decay", "decay_rate", "float"), ("MaxGain", "max_gain", "float"),
            ("InitialGain", "initial_gain", "float"), ("HangTime", "hang_time", "unsigned int")):
        signature = f"void Agc<T>::set{name}({kind} {arg}) {{"
        replace(cpp, signature, signature + "\n    std::lock_guard<std::mutex> lock(this->processMutex);")


def port_pycsdr(source, replace):
    path = source / "src/agc.cpp"
    replace(path, "#include <csdr/agc.hpp>", "#include <csdr/agc.hpp>\n#include <cmath>")
    anchor = "static PyMethodDef Agc_methods[] = {"
    replace(path, anchor, """template <typename T>
static bool configureTyped(Agc* self, float attack, float decay, unsigned int hang, float ref, float maximum) {
    auto agc = dynamic_cast<Csdr::Agc<T>*>(self->module);
    if (agc == nullptr) return false;
    agc->configure(attack, decay, hang, ref, maximum);
    return true;
}

static PyObject* Agc_configure(Agc* self, PyObject* args) {
    float attack, decay, ref, maximum;
    unsigned int hang;
    if (!PyArg_ParseTuple(args, "ffIff", &attack, &decay, &hang, &ref, &maximum)) return NULL;
    if (!std::isfinite(attack) || !std::isfinite(decay) || !std::isfinite(ref) ||
        !std::isfinite(maximum) || attack <= 0 || attack >= 1 || decay <= 0 ||
        decay > 1 || ref <= 0 || ref > 1 || maximum < 1) {
        PyErr_SetString(PyExc_ValueError, "invalid AGC control parameters");
        return NULL;
    }
    if (configureTyped<float>(self, attack, decay, hang, ref, maximum) ||
        configureTyped<short>(self, attack, decay, hang, ref, maximum) ||
        configureTyped<Csdr::complex<float>>(self, attack, decay, hang, ref, maximum)) Py_RETURN_NONE;
    PyErr_SetString(PyExc_RuntimeError, "unsupported AGC format");
    return NULL;
}

static PyObject* Agc_getGain(Agc* self, PyObject*) {
    if (auto agc = dynamic_cast<Csdr::Agc<float>*>(self->module)) return PyFloat_FromDouble(agc->getGain());
    if (auto agc = dynamic_cast<Csdr::Agc<short>*>(self->module)) return PyFloat_FromDouble(agc->getGain());
    if (auto agc = dynamic_cast<Csdr::Agc<Csdr::complex<float>>*>(self->module)) return PyFloat_FromDouble(agc->getGain());
    PyErr_SetString(PyExc_RuntimeError, "unsupported AGC format");
    return NULL;
}

""" + anchor + """
    {"configure", (PyCFunction) Agc_configure, METH_VARARGS, "Set atomic native AGC coefficients"},
    {"getGain", (PyCFunction) Agc_getGain, METH_NOARGS, "Read actual native AGC gain"},""")
    stub = source / "pycsdr/modules.pyi"
    replace(stub, "class Agc(Module):", """class Agc(Module):
    def configure(self, attack: float, decay: float, hang: int, reference: float, maximum: float) -> None:
        ...

    def getGain(self) -> float:
        ...
""")
