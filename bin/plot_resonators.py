#!/usr/bin/env python

import numpy as np
from numpy import pi
import pylab as pl
import scipy.signal
import sys, time, argparse, os
import IPython

from PyPDF2 import PdfFileMerger

from  umux import roach2_data as r2
from  umux import dsp_interface

pl.ion()

def plot_bands(S21_file, tone_file, boundaries, bands, fname):
    
    data = np.loadtxt(S21_file)
    f = data[:,0]
    S21 = data[:,1] + data[:,2]*1j
    
    tones = r2.read_tune_file(tone_file)
    
    pl.figure(bands[-1]+1)
    pl.gcf().set_size_inches(10.0, 4.0, forward=True)
    pl.clf()
    pl.plot(f, np.abs(S21))
    pl.xlim([f[0], f[-1]])
    pl.plot([boundaries[1], boundaries[1]], [0, 10], '--k')
    pl.plot([boundaries[2], boundaries[2]], [0, 10], '--k')
    pl.plot([boundaries[3], boundaries[3]], [0, 10], '--k')
    pl.title("Bands %d - %d" % (bands[0], bands[-1]))
    pl.xlim([boundaries[0], boundaries[4]])
    pl.xlabel('Frequency (MHz)')
    pl.ylabel('S21 (arb)')
    pl.savefig('%s.full.pdf' % fname)
    
    def plot_band(band, lower, upper):
        pl.figure(band)
        pl.gcf().set_size_inches(10.0, 4.0, forward=True)
        pl.clf()
        pl.plot(f, np.abs(S21))
        for ch in range(128):
            if tones['tone.enable'][ch] == 1:
                freq_up = tones['tone.up_freq'][ch]
                if lower <= freq_up and freq_up <= upper:
                    pl.plot([freq_up, freq_up], [0.6, 10], '--k')
                    pl.text(freq_up, 0.1, '%d' % ch, fontsize=6, ha='center')
        pl.xlim([lower, upper])
        pl.title("Band %d" % band)
        pl.xlabel('Frequency (MHz)')
        pl.ylabel('S21 (arb)')
        pl.savefig('%s.%d.pdf' % (fname, band))
    
    plot_band(bands[0], boundaries[0], boundaries[1])
    plot_band(bands[1], boundaries[1], boundaries[2])
    plot_band(bands[2], boundaries[2], boundaries[3])
    plot_band(bands[3], boundaries[3], boundaries[4])

    x = ['%s.full.pdf' % fname] + ['%s.%s.pdf' % (fname, k) for k in bands]
    merger = PdfFileMerger()
    for pdf in x:
        merger.append(open("%s" % (pdf), 'rb'))
    with open("%s.pdf" % fname, "wb") as fout:
        merger.write(fout)
    
    for pdf in x:
        os.remove(pdf)


'''
plot_bands('/data/umux/tones/sledge03/bands1234.txt',
           '/data/umux/tones/sledge03/bands1234',
           [4970, 5100, 5226, 5352, 5474], [1, 2, 3, 4], 'bands1234')

plot_bands('/data/umux/tones/sledge03/bands5678.txt',
           '/data/umux/tones/sledge03/bands5678',
           [5480, 5592, 5728, 5845, 5960], [5, 6, 7, 8], 'bands5678')
'''

plot_bands('/data/umux/2020/0309/sledge03.bands12345678.txt',
           '/data/umux/tones/sledge03.2/bands1234',
           [4960, 5100, 5226, 5352, 5474], [1, 2, 3, 4], 'bands1234')

plot_bands('/data/umux/2020/0309/sledge03.bands5678.txt',
           '/data/umux/tones/sledge03.2/bands5678',
           [5480, 5592, 5728, 5845, 5960], [5, 6, 7, 8], 'bands5678')

