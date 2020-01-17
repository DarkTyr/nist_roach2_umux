# README #

This README describes how to install the Micorwave SQUID Multiplexing software for the NIST Multiplexing electronics.

## What is this repository for? ###

* Microwave SQUID Multiplexing Respository
* Version 1.0
* [Learn Markdown](https://bitbucket.org/tutorials/markdowndemo)

## ROACH2 Computer setup

We use XUbunt 16.04 at NIST, but we don’t think that XUbuntu vs Ubuntu should make a difference for any of the following, so you should be able to get this working on Ubuntu as well. You should also be able to get this working on Redhat, but you will need to modify the instructions accordingly.

### General Computer Setup

* `sudo apt-get update`
* `sudo apt-get dist-upgrade`
* `sudo apt-get install ssh git gitg subversion autoconf g++ gfortran libzmq3-dev libzmqpp3 libzmqpp-dev fftw3-dev tkcvs ddd libfltk1.3-dev build-essential wireshark pkg-config libtool automake htop`
* Setup serial communication. Replace pcuser with other users as needed.
        sudo adduser pcuser dialout or sudo usermod -a -G dialout $USER
* Ubuntu 14.04 comes with an older git (1.9.1). To get the latest stable version, do:
        sudo add-apt-repository ppa:git-core/ppa
        sudo apt-get update && sudo apt-get dist-upgrade
* Install 10 gbe card and configure. Our entries in `/etc/network/interfaces` look like the following (you may need to modify the address, netmask, and broadcast values):


        # upper 10gbe
        auto eth2
        iface eth2 inet static
        address 192.168.3.1
        netmask 255.255.255.0
        network 192.168.3.0
        broadcast 192.168.3.255
        mtu 9000
  Note: MTU is the maximum allowable ethernet packet length. Since each UDP packet always maps to exactly one ethernet packet, if you want large UDP packets, you must have a high MTU; we are using 9000 currently.
* Depending on your firewall settings, you may need to explicitly allow UDP packets from the ROACH2. On ubuntu we do the following:


        sudo ufw allow proto udp from 192.168.3.0/24
        
* In order to avoid dropping packets at high data rates, SO_RCVBUF [1] must be set to a much higher value than the default (using the setsockopt(2) system call). Through experimentation at NIST, we found that setting the value higher than 536870912 (2^29) did not help. On a different computer, the maximum useful value could be different.
  A kernel parameter (net.core.rmem_max) determines the maximum value that SO_RCVBUF can be set to, so this must also be set. Do this by adding a line to o the /etc/sysctl.conf file and then rebooting:

        # This allows us to receive fast UDP data from the ROACH2
        net.core.rmem_max=536870912

  If you want to temporarily change this value for testing purposes, you can do it at the command line (but the value will not persist after rebooting): `sudo sysctl -w net.core.rmem_max=536870912`

## Python Setup

We now recommend installing the anaconda distribution of Python. This has several advantages:

* It gives you easy access to all the most recent versions of numpy and scipy (instead of being limited to whatever versions are supported by the package manager of your OS)
* It makes it easy to maintain completely independent python environments, not only in terms of what packages are installed, but also what version of python is used in each environment.
* It automatically handles package depencies for you, including what versions of packages are and aren’t supported by other packages.

If you would prefer to install python in some other way, you are free to do so, but you will need to modify the following instructions.

* Download NIST python repositories from bitbucket. You can place these repositories anywhere.

        cd <repo directory home>
        git clone https://bitbucket.org/nist_microcal/nist_qsp_readout.git
        git clone https://bitbucket.org/nist_microcal/nist_qsp_umux.git

* Install anaconda python
  * Download the python3 anaconda from https://www.anaconda.com/download. Note: although we use python2 in our work, we still recommend using the python3 version of anaconda, so that you can more easily use python3 in the future if needed
  * Follow the installation instructions
  * I typically place the install into a `$HOME/installs directory`, but you can install it anywhere you like
  * You’ll need to add a line like the following to your .bashrc, so that the conda script is available. You use this script to create environments, install packages, etc.

        source $HOME/installs/anaconda3/etc/profile.d/conda.sh

* Create and activate an environment for the roach2 infrastructure

        conda create --name roach2
        conda activate roach2

* Install required packages. Note that we are pinning to particular version numbers of some packages

        conda install python=2 numpy scipy ipython=1.2 matplotlib=1.3 pyqt=4 pandas sympy nose pyserial=2
        pip install construct==2.5.2 katcp==0.5.5 corr==0.7.3

* Install NIST instruments package into the roach2 environment

        cd <repo directory home>
        (cd nist_qsp_readout/instruments && python setup.py install)
        (cd nist_qsp_readout/bluebox && python setup.py install)
        (cd nist_qsp_readout/named_serial && python setup.py install)

* Build the `ruc` program (used to read UDP packets from the ROACH2)

        cd <repo directory home>
        (cd nist_qsp_umux/c && make)

* Install the umux software into the roach2 environment

        cd <repo directory home>
        (cd nist_qsp_umux && python setup.py install)

* Copy the example dsprc file into /etc. Then edit the file for your particular environment.

        sudo cp <repo directory home>/nist_qsp_umux/etc/dsprc /etc

## ROACH2 Programming Files
Located in the bof_files directory there are a series of bof files to program the ROACH2 with. The main additions to this list are the two appended with twoMHz_. These are full bandwidth, DDS/DDC based, firmwares for use with two MHz wide FWHM resonators. If you pull the latest software from the repository it would behove you to also use the firmware from the bof_files directory as they have been tested together (Hence some naming differences). 
