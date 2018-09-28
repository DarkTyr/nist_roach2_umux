from setuptools import setup
from setuptools.extension import Extension

if __name__ == "__main__":

    setup(name='umux',
          version='0.1',
          #author='',
          #author_email='joe.fowler@nist.gov',
          #url='https://bitbucket.org/joe_fowler/mass',
          description='Infrastructure for operating umux readout systems',
          packages=['umux'], 
          scripts=['c/ruc', 'bin/take_iv', 'bin/r2g'],
          )
