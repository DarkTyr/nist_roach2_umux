#
# I tried using setuptools, but it was screwing up my
# script installations. No idea why. But using distutils fixes it.
#
from distutils.core import setup

if __name__ == "__main__":

    setup(name='umux',
          #version='0.1',
          #author='',
          #author_email='joe.fowler@nist.gov',
          #url='https://bitbucket.org/joe_fowler/mass',
          description='Infrastructure for operating umux readout systems',
          packages=['umux'], 
          scripts=['c/ruc', 'bin/take_iv', 'bin/r2g', 'bin/take_noise_data'],
          )
