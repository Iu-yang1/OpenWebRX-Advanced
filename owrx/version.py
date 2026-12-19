from distutils.version import LooseVersion

_versionstring = "1.2.133+advanced.v2.4.2"
looseversion = LooseVersion(_versionstring)
openwebrx_version = "v{0}".format(looseversion)
