import numpy as np
import pylab as pl
from numpy import pi
import scipy.signal
import sys
import glob
import time
import string

import bluebox

def fit_circle_taubin(X, Y):

    '''
    This code was ported from the following MATLAB code,
    found at http://people.cas.uab.edu/~mosya/cl/TaubinSVD.m
    %--------------------------------------------------------------------------
    %  
    %     Algebraic circle fit by Taubin
    %      G. Taubin, "Estimation Of Planar Curves, Surfaces And Nonplanar
    %                  Space Curves Defined By Implicit Equations, With 
    %                  Applications To Edge And Range Image Segmentation",
    %      IEEE Trans. PAMI, Vol. 13, pages 1115-1138, (1991)
    %
    %     Input:  XY(n,2) is the array of coordinates of n points x(i)=XY(i,1), y(i)=XY(i,2)
    %
    %     Output: Par = [a b R] is the fitting circle:
    %                           center (a,b) and radius R
    %
    %     Note: this is a version optimized for stability, not for speed
    %
    %--------------------------------------------------------------------------
    centroid = mean(XY);   % the centroid of the data set
    
    X = XY(:,1) - centroid(1);  %  centering data
    Y = XY(:,2) - centroid(2);  %  centering data
    Z = X.*X + Y.*Y;
    Zmean = mean(Z);
    Z0 = (Z-Zmean)/(2*sqrt(Zmean));
    ZXY = [Z0 X Y];
    [U,S,V]=svd(ZXY,0);
    A = V(:,3);
    A(1) = A(1)/(2*sqrt(Zmean));
    A = [A ; -Zmean*A(1)];
    Par = [-(A(2:3))'/A(1)/2+centroid , sqrt(A(2)*A(2)+A(3)*A(3)-4*A(1)*A(4))/abs(A(1))/2];
    '''
    if np.all(X == 0) and np.all(Y == 0):
        return (0, 0, 0)
    n = len(X)
    Xcent = np.mean(X)
    Ycent = np.mean(Y)
    X = X.reshape((n,1)) - Xcent # centering data
    Y = Y.reshape((n,1)) - Ycent # centering data
    Z = X*X + Y*Y
    Zmean = np.mean(Z)
    Z0 = (Z-Zmean)/(2*np.sqrt(Zmean))
    ZXY = np.concatenate((Z0, X, Y), 1)
    (U,S,V)=np.linalg.svd(ZXY,0)
    A = V[2,:]
    A[0] = A[0]/(2*np.sqrt(Zmean))
    A = np.append(A, -Zmean*A[0])
    xc = -(A[1])/A[0]/2 + Xcent
    yc = -(A[2])/A[0]/2 + Ycent
    r = np.sqrt(A[1]*A[1] + A[2]*A[2] - 4*A[0]*A[3])/np.abs(A[0])/2 
    return (xc, yc, r)


def fit_circle_kasa(x, y):
    '''Originally ported from MATLAB code from Ben Mates.'''
    A = np.transpose(np.vstack((x, y, np.ones(x.shape))))
    B = - x**2 - y**2
    
    fit = np.linalg.lstsq(A,B)
    fit = fit[0]
    x0 = -fit[0]/2
    y0 = -fit[1]/2
    r = np.sqrt( (fit[0]**2 + fit[1]**2)/4 - fit[2]) 
    return (x0, y0, r)
    
def fit_circle(x, y, method='kasa'):
    """Fit a set of points to a circle.
    
    Two 'algebraic' algorithms are supported: 'kasa' and 'taubin'. Taubin seems
    clearly superior, but is not the default for backward-compatibilty reasons.
    A dense yet helpful paper that describes fitting to cicles is [1], and
    further references by one of the authors has MATLAB code for several
    different methods[2]

    [1]: https://pdfs.semanticscholar.org/c28f/99117cb58e18d15289b8f99829cf8df0e732.pdf
    [2]: http://people.cas.uab.edu/~mosya/cl/index.html
    """

    if method.lower() == 'kasa':
        (x0, y0, r) = fit_circle_kasa(x, y)
    elif method.lower() == 'taubin':
        (x0, y0, r) = fit_circle_taubin(x, y)
    else:
        raise ValueError("fit_circle() does not support the '%s' method" % method)
    
    aa = np.arange(0,2*pi,0.001)
    xvals = x0 + r * np.cos(aa)
    yvals = y0 + r * np.sin(aa)
    
    return (x0, y0, r, xvals, yvals)

def unwrap_phase(phase_raw):
    """Unwrap large phase changes"""
    phase_out = np.zeros_like(phase_raw)
    phase_out[0] = phase_raw[0]
    tot = 0
    for k in xrange(1,len(phase_raw)):
        if (phase_raw[k] - phase_raw[k-1]) > pi:
            tot = tot - 2*pi
        elif (phase_raw[k] - phase_raw[k-1]) < -pi:
            tot = tot + 2*pi
        phase_out[k] = phase_raw[k] + tot

    return phase_out

def is_float(s):
    """Return True if argument is a float"""
    try:
        float(s)
        return True
    except ValueError:
        return False
    
def is_int(s):
    """Return True if argument is an int"""
    try:
        int(s)
        return True
    except ValueError:
        return False

def str_to_type(var):
    """Turn argument into an int, float, or array, as appropriate"""
    var = var.strip()
    if var[0] == '[':
        var = var.replace("[", "").replace("]", "").strip()
        if len(var) > 0 and var[-1] == ',':
            var = var[:-1]
        if var == '':
            out = []
        else:
            var_lst = var.split(",")
            out = [str_to_type(v) for v in var_lst]
    elif is_int(var):
        out = int(var)
    elif is_float(var):
        out = float(var)
    else:
        out = var
    return out

def read_tune_file(fname):
    """Read in a tune file, and return key/value pairs as a dictionary"""
    myvars = {}
    try:
        with open(fname) as myfile:
            for line in myfile:
                line = line.partition("#")[0].strip()
                if len(line) > 0:
                    (name, var) = line.partition("=")[::2]
                    if string.find(var, "[") != -1 and string.find(var, "]") == -1:
                        # we have an array, and it isn't finished yet. so start getting more lines, and join them to this
                        continue_cond = True
                        while continue_cond:
                            next_line = myfile.next().partition("#")[0].strip()
                            var += next_line
                            if string.find(next_line, "]") > -1:
                                continue_cond = False
                    var = str_to_type(var)
                    myvars[name.strip()] = var
    except Exception as ex:
        print "Exception: ", ex
    return myvars

def write_tune_file(fname, myvars):
    """Write a tune file, using key/value pairs in a dictionary"""
    try:
        with open(fname, 'w') as myfile:
            for (k,v) in myvars.items():
                myfile.write('%s=' % k)
                if isinstance(v, (list, tuple, np.ndarray)) and not isinstance(v, basestring):
                    myfile.write("[ ")
                    for k in xrange(len(v)):
                        myfile.write(str(v[k]))
                        myfile.write(", ")
                        if k % 8 == 7:
                            myfile.write("\n")
                    myfile.write("]")
                else:
                    myfile.write(str(v))
                myfile.write('\n')
    except Exception as e:
        print "Error on writing file"
        print e

def coadd_by_period(arr, period):
    """Co-add an array across a given period"""
    if arr.ndim == 1:
        out_shape = period
    else:
        out_shape = (period,arr.shape[1])
    if arr.dtype == 'int16' or arr.dtype == 'int32' or arr.dtype == 'int64':
        out = np.zeros(out_shape, dtype='float64')
    else:
        out = np.zeros(out_shape, dtype=arr.dtype)
    n_period = arr.shape[0] / period
    for k in xrange(n_period):
        if arr.ndim == 1:
            out += arr[(k*period):((k+1)*period)]
        else:
            out += arr[(k*period):((k+1)*period),:]
    out = out / n_period
    return out

def ddc(sig, freq, phase, filt_freq=5e6, deci=8, stop_atten=-100):
    t = np.arange(0,len(sig))/256e6
    sig_ddc = sig * np.exp(-1j*2*np.pi*(freq*t + phase*np.pi/180))
    
    # simple filter in frequency domain
    N = len(t)
    SIG_DDC = np.fft.fft(sig_ddc)
    freqs = 1/(t[-1] - t[0]) * np.concatenate((np.arange(0,N/2+1), np.arange(N/2-1,0,-1)))
    atten_fact = 10.0**(stop_atten/20.0)
    print 'atten_fact', atten_fact
    filt = np.ones_like(SIG_DDC)*atten_fact
    filt[freqs < filt_freq] = 1.0
    
    sig_ddc_filt = np.fft.ifft(SIG_DDC * filt)
    
    '''
    taps = np.loadtxt('fir.txt')
    sig_ddc_filt = scipy.signal.lfilter(taps, 1, sig_ddc)
    '''
    
    sig_ddc_filt_deci = sig_ddc_filt[0::deci]
    t_deci = t[0::deci]

    return (sig_ddc_filt_deci, t_deci)

    
class R2Data(object):
    """Class representing data acquired from the ROACH2"""

    
    def __init__(self, fname=None, content=None, fs=None, fr=None, log=True, pack_to_read=None, start=None, twos=True):

        #self.tune = read_tune_file("res.tune")
        self.tune = None
        
        self.log = log
        
        if fname != None:
            with open(fname) as f:
                if pack_to_read == None:
                    content = f.read()
                else:
                    content = f.read(32 + 8000*pack_to_read)
    
            self.fname = fname
        else:
            self.fname = None

        # The first byte gives you the format version
        self.version = np.fromstring(content[0:1], dtype='u1')[0]
        
        # Figure out number of samples, etc
        self.n_chan   = np.fromstring(content[18:20], dtype='>u2')[0]
        self.n_samp   = np.fromstring(content[20:22], dtype='>u2')[0]
        self.flags    = np.fromstring(content[22:24], dtype='>u2')[0]
        self.packet_num = np.fromstring(content[24:32], dtype='>u8')[0]
        self.npackets = np.fromstring(content[2:6], dtype='<u4')[0]
    
        # R2 doesn't yet send floats, so no code for them.
        self.is_complex = (self.flags & 0x10) > 0
        self.is_signed  = (self.flags & 0x04) > 0
        self.word_len   = 1 << (self.flags & 0x3)
        
        # The data is stored as big-endian, but we want to be sure to
        # store it in memory as native byte-order. The following does that.
        if self.is_signed:
            dtype = "i%d" % self.word_len
        else:
            dtype = "u%d" % self.word_len
        self.data = np.fromstring(content[32:], dtype=">%s" % dtype).astype(dtype)
        
        if self.log:
            print "Packets: %d Channels: %d Samples / Packet: %d Complex: %s dtype: %s" % (self.npackets, self.n_chan, self.n_samp, self.is_complex, dtype)
        
        # adc mode is different in several ways, so call it out.
        # xxx should be better way to identify this!
        self.adc_mode = (self.word_len == 2 and self.is_signed)
        
        # extract sync bit
        if self.adc_mode:
            self.sync = (self.data[0::2] >> 15) & 0x1
        elif self.is_complex:
            self.sync = (self.data[0::2] >> (8*2*self.word_len - 1)) & 0x1
        else:
            self.sync = (self.data >> (8*self.word_len - 1)) & 0x1

        # extract AC-bias sync bit
        if self.adc_mode:
            self.sync_ac = self.data[0::2] & 0x1
        elif self.is_complex:
            self.sync_ac = self.data[0::2] & 0x1
            self.sync_ac.shape = (-1, self.n_chan)
        else:
            self.sync_ac = self.data & 0x1
            self.sync_ac.shape = (-1, self.n_chan)

        if twos:
            # In the mode where we report the raw ADC output, the 16-bit
            # "signed" numbers are really 13-bit signed numbers with 3
            # bits prepended on the left. The following bit-twiddling
            # converts this to the equivalent 16-bit signed number.
            if self.adc_mode:
                self.data = (self.data & 0xFFF) - ((1<<12) & self.data)
        
            # xxx not handling all cases here! signed, unsigned, all byte widths
            if self.word_len == 4:
                # convert 31-bit two's complement to 32-bit twos's complement
                self.data = (self.data & 0x3FFFFFFF) - ((1<<30) & self.data)
                
        if self.is_complex:
            self.data.shape = (-1,2*self.n_chan)
            self.data = self.data[:,0::2] + self.data[:,1::2]*1j
        else:
            self.data.shape = (-1,self.n_chan)

        if fs == None:
            # assume 128000 packets / second, which (so far) is always the case
            self.fs = 128000 * self.n_samp
        else:
            self.fs = fs

        if fr == None:
            self.fr = self.tune['fr']
        else:
            self.fr = fr

        self.fr_len = int(self.fs/self.fr)
        
    def n_fr(self):
        """Return number of flux ramps in data"""
        return int(self.data.shape[0]/self.fr_len)

    def savetext(self, fname=None):
        """Save data as a text file"""
        if fname == None:
            prefix = self.fname
        else:
            prefix = fname

        if self.is_complex:
            for k in xrange(self.n_chan):
                np.savetxt('%s-ch%d-real.txt' % (prefix, k), np.real(self.data[:,k]), fmt='%d')
                np.savetxt('%s-ch%d-imag.txt' % (prefix, k), np.imag(self.data[:,k]), fmt='%d')
        else:
            for k in xrange(self.n_chan):
                np.savetxt('%s-ch%d.txt' % (prefix, k), self.data[:,k], fmt='%d')
        
    def demod(self, fr_offset=15, fr_period=None, n_phi0=None, unwrap=True, self_tune=False, fcut=None, no_arctan_2=False, no_mix=False):
        """Perform flux ramp demodulation on the data, identifying ramps with sync bit"""

        # Lets get tuning info
        if not self_tune:
            # read proper tune file
            files = glob.glob('[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_*.tune')
            files.sort()
            files.reverse()
            found = False
            
            # if this acqusition has a filename, use most recent tune
            # file that is not after this file. If it does not have a
            # filename, use the most recent.
            if self.fname == None:
                f = files[0]
                if self.log:
                    print 'Using tune file', f
                ttune = read_tune_file(f)
                found = True
            else:
                for f in (files):
                    if int(f[0:10]) <= int(self.fname[0:10]):
                        if self.log:
                            print 'Using tune file', f
                        ttune = read_tune_file(f)
                        found = True
                        break

            if not found:
                print 'ERROR: could not find tune file' # xxx raise error

            # We assume that the tune file was acquired using the same
            # flux ramp amplitude as use for this file, but the flux
            # ramp frequency may be different. So adjust the
            # periods.
            n_phi0 = ttune['tune.nphi0']
            fr_period = (n_phi0*np.array(ttune['tune.period']) * ttune['tune.fr'] / self.fr).astype(dtype=int)
            x0 = ttune['tune.x0']
            y0 = ttune['tune.y0']
        
        else:
            if fr_period == None:
                fr_period = self.tune['fr.period']
            if n_phi0 == None:
                n_phi0 = self.tune['fr.n_phi0']
        
            # will need this to center and rotate
            (c,s,ss) = self.coadd_by_ramp()
            x0 = np.zeros(self.n_chan)
            y0 = np.zeros(self.n_chan)
            for ch in xrange(self.n_chan):
                (x0[ch], y0[ch], rr, xvals, yvals) = fit_circle(np.real(c[:,ch]), np.imag(c[:,ch]))

        # Falling edge of sync bit indicates ramp reset, some number
        # of samples later. So prior index is the end of each ramp.
        s = self.sync[::self.n_chan]
        ramp_end = np.array(np.nonzero( (s[1:] - s[:-1]) == -1 )) + fr_offset - 1
        ramp_end = ramp_end[ramp_end > np.amax(fr_period)]
        
        n_fr = ramp_end.shape[0]

        #print self.n_fr(), n_fr, ramp_end.shape, ramp_end
        if no_arctan_2:
            ang = np.zeros((n_fr, self.n_chan), dtype='complex128')
        else:
            ang = np.zeros((n_fr, self.n_chan))

        for ch in xrange(self.n_chan):
            # filter if requested
            if fcut == None:
                sig = self.data[:,ch]
            else:
                sig = filter(self.data[:,ch], self.fs, fcut)

            if not no_mix:
                if sig.dtype == np.dtype('int32'):
                    sig = sig.astype('float64')
                else:
                    ## center and rotate
                    sig = sig * (-x0[ch] + 1j*y0[ch]) + x0[ch]**2 + y0[ch]**2
                    sig = np.arctan2(np.imag(sig), np.real(sig))

                cos_mix = np.cos(2*pi*n_phi0*np.arange(0,fr_period[ch])/fr_period[ch])
                sin_mix = np.sin(2*pi*n_phi0*np.arange(0,fr_period[ch])/fr_period[ch])
                
            for k in xrange(0,n_fr):
                r = sig[(ramp_end[k] - fr_period[ch]):ramp_end[k]]
                if no_mix:
                    cdm = np.sum(np.real(r))
                    sdm = np.sum(np.imag(r))
                else:
                    cdm = np.sum(cos_mix * r)
                    sdm = np.sum(sin_mix * r)
                if no_arctan_2:
                    ang[k-1,ch] = cdm + 1j*sdm
                else:
                    ang[k-1,ch] = np.arctan2(-sdm, cdm)
        
        if unwrap == True:
            for ch in xrange(self.n_chan):
                ang[:,ch] = unwrap_phase(ang[:,ch])

        return ang / (2*pi)  # units of Phi0
        
    def demod_old(self, fr_period=None, fr_is_real=None, n_phi0=None, unwrap=True):
        """Perform flux ramp demodulation on the data"""

        if fr_period == None:
            fr_period = self.tune['fr.period']
        if fr_is_real == None:
            fr_is_real = self.tune['fr.real']
        if n_phi0 == None:
            n_phi0 = self.tune['fr.n_phi0']

        ang = np.zeros((self.n_fr(), self.n_chan))
        for ch in xrange(self.n_chan):
            if fr_is_real[ch]:
                sig = np.real(self.data[:,ch])
            else:
                sig = np.imag(self.data[:,ch])
            cos_mix = np.cos(2*pi*n_phi0*np.arange(0,fr_period[ch])/fr_period[ch])
            sin_mix = np.sin(2*pi*n_phi0*np.arange(0,fr_period[ch])/fr_period[ch])
            for k in xrange(self.n_fr()):
                r = sig[((k+1)*self.fr_len - fr_period[ch]):((k+1)*self.fr_len)]
                cdm = np.sum(cos_mix * r)
                sdm = np.sum(sin_mix * r)
                ang[k,ch] = np.arctan2(-sdm, cdm)
        
        if unwrap == True:
            for ch in xrange(self.n_chan):
                ang[:,ch] = unwrap_phase(ang[:,ch])

        return ang / (2*pi)  # units of Phi0
        
    def coadd_by_ramp(self, fcut=None):
        if fcut == None:
            ramp = coadd_by_period(self.data, self.fr_len)
        else:
            ramp = coadd_by_period(filter(self.data, self.fs, fcut), self.fr_len)
        if self.adc_mode:
            sync_ramp = coadd_by_period(self.sync, self.fr_len)
            sync_ramp_reduced = sync_ramp
        else:
            sync_ramp = coadd_by_period(self.sync, self.fr_len*self.n_chan)
            sync_ramp_reduced = sync_ramp[::self.n_chan]

        return (ramp, sync_ramp, sync_ramp_reduced)

    def ddc(self, freq, phase):
        if not self.adc_mode:
            print 'ERROR: must be ADC data'
            return
        
        sig = self.data[:,0] + 1j*self.data[:,1]

        return ddc(sig, freq, phase)
        
    def coadd_and_rotate(self):
        pass

    def res_circle(self, ch):
        """Fit data to a resonance circle"""
        ramp = self.coadd_by_ramp()
        I = np.real(self.data[:,ch])
        Q = np.imag(self.data[:,ch])
        return fit_circle(I, Q)

    def res_circle_coadd(self, ch):
        """Fit data coadded for all flux ramps to a resonance circle"""
        ramp, sync_ramp, reduced = self.coadd_by_ramp()
        I = np.real(ramp[355:,ch])
        Q = np.imag(ramp[355:,ch])
        return fit_circle(I, Q, method='taubin')

    def quick_look(self, welch=False, window='boxcar', df=125, self_tune=False, frdm=False):
        """Plot a "Quick Look" of the data: demodulated data and power spectra"""
        
        ang = np.zeros_like(self.data).astype('float64')
        if frdm:
            for ch in xrange(self.n_chan):
                print 'here', ch
                ang[:,ch] = (self.data[:,ch]/2.0**29)/(2*pi)
        else:
            ang = self.demod(self_tune=self_tune)

        Pxx = None
        for ch in xrange(self.n_chan):
            if welch:
                f, Pxx1 = scipy.signal.welch(ang[:,ch], self.fr, nperseg=self.fr/df)
            else:
                f, Pxx1 = scipy.signal.periodogram(ang[:,ch], self.fr, window=window)
            if Pxx == None:
                Pxx = np.zeros((Pxx1.shape[0],ang.shape[1]))
            Pxx[:,ch] = Pxx1
        
        print f[0:5]

        cols = ['#e41a1c', '#377eb8', '#4daf4a', '#984ea3', '#ff7f00', '#ffff33', '#a65628', '#f781bf']
        pl.clf()
        pl.subplot(2,1,1)
        for ch in xrange(self.n_chan):
            pl.plot(np.arange(0,ang.shape[0])/self.fr*1000,ang[:,ch], color=cols[ch])
        pl.title('Demodulated Signals')
        pl.xlabel('Time (ms)')
        pl.ylabel('Flux Offset ($\Phi_0$)')
        #pl.ylim([-0.6, 0.6])
        pl.legend(['0', '1', '2', '3'])
        pl.subplot(2,1,2)
        for ch in xrange(self.n_chan):
            pl.loglog(f[1:], 1e6*np.sqrt(Pxx[1:,ch]), color=cols[ch])
        pl.title('Demodulated Signal Power Spectra')
        pl.xlabel('Frequency (Hz)')
        pl.ylabel('Noise Power ($\mu\Phi_0$ / $\sqrt{\mathrm{Hz}}$ )')
        pl.xlim([df, np.amax(f)])
        pl.ylim([1e0, 1e2])

    def get_Phi(self,channels):
        """ Return data unwrapped and converted to flux """

        if self.data.dtype == 'int32':
            phi = np.unwrap(pi*self.data[:,channels]/2.0**29,axis=0)/(2*pi)
        else:
            phi = np.unwrap(pi*self.data[:,channels]/2.0**13,axis=0)/(2*pi)

        return phi



def filter(sig_ddc, fs, fcut):
    # simple filter in frequency domain
    N = sig_ddc.shape[0]
    SIG_DDC = np.fft.fft(sig_ddc)
    freqs = (fs/N) * np.concatenate((np.arange(0,N/2+1), np.arange(N/2-1,0,-1)))
    filt = np.zeros_like(SIG_DDC)
    filt[freqs < fcut] = 1.0
    sig_ddc_filt = np.fft.ifft(SIG_DDC * filt)
    return sig_ddc_filt

    
def mfft(x, fs, window='hann', zero=False):
    """FFT, with following features: (1) if real input, only return positive frequencies (2)
    also return the frequency for each bin (3) don't return the zero frequency bin (4) hann window"""
    
    N = len(x)
    maxf =  N/2 + 1 # Note: depends on python's integer division rules
    if window == 'hann':
        X = np.fft.fft((x-np.mean(x))*scipy.signal.hann(N))
    else:
        if zero:
            X = np.fft.fft(x)
        else:
            X = np.fft.fft(x-np.mean(x))
    if x.dtype == np.complex:
        minf = -N/2 + 1 # Note: depends on python's integer division rules
        if zero:
            f = np.concatenate((np.arange(minf,1), np.arange(1,maxf))) * fs/N
            X = np.concatenate((X[maxf:N], X[0:maxf]))
        else:
            f = np.concatenate((np.arange(minf,0), np.arange(1,maxf))) * fs/N
            X = np.concatenate((X[maxf:N], X[1:maxf]))
    else:
        f = np.arange(1,maxf) * fs / N
        X = X[1:maxf]
    return (X, f)



if __name__ == '__main__':
    """Very basic plot of data"""
    rd = R2Data(sys.argv[1])

    for k in xrange(rd.n_chan):
        pl.figure()
        if rd.is_complex:
            pl.plot(np.real(rd.data[:,k]), '.-', label='Channel %d (real)' % k)
            pl.plot(np.imag(rd.data[:,k]), '.-', label='Channel %d (imag)' % k)
        else:
            pl.plot(rd.data[:,k], '.-', label='Channel %d' % k)
        pl.title("Data")
        pl.xlabel('Sample Number')
        pl.legend()
 
    for k in xrange(rd.n_chan):
        pl.figure()
        (Dc,f) = mfft(rd.data[:,k], rd.fs)
        pl.semilogy(f/1e6, abs(Dc), label='Channel %d' % k)
        pl.title("FFT")
        pl.xlabel('Frequency (MHz)')
        pl.legend()

    pl.show()

