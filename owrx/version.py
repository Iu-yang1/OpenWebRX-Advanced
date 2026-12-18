from distutils.version import LooseVersion

_versionstring = "1.2.133+advanced.v2.3.0.dev1"
looseversion = LooseVersion(_versionstring)
openwebrx_version = "v{0}".format(looseversion)
