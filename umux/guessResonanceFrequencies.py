# f0guesses = guessResonanceFrequencies(f,z,bw)
#
# This function takes as inputs a numpy vector of frequency values, f, a complex numpy vector of S21
# values, z, and a user guess at the typical bandwidth of the resonances. It first attempts to remove
# the cable delay from the data. Then it creates a digital filter for a smoothed 2nd derivative of
# the data, using the user guess at bandwidth to define a safe cut-off of the smoothing low-pass.
# Applying this filter to the unwrapped angle of the complex data, it finally searches for downwards-
# going zero-crossings, which, if the filter has sufficiently smoothed out the noise, should
# correspond to the points of fastest angular change on the resonance circles. These frequencies are
# then returned as a python list.
#
# Note that this function should only be used to guess at resonance frequencies. A more complete fit,
# taking into account things like launch effects, should be used for precise resonance frequency
# determination.
#
# Example usage:
#
# import guessResonanceFrequencies as grf
# f0guesses = grf.guessResonanceFrequencies(f,z,bw)

import numpy as np
import pylab as pl
import warnings

def guessResonanceFrequencies(f, z, bw, plot=True):

    nhbw = np.round(bw/(2*(f[1]-f[0]))) # samples per appoximate half-bandwidth
    print nhbw
    rawphase = np.unwrap(np.angle(z))

    # Quick least-squares fit to line y = ax  +b (should replace with function)
    S = len(z)
    Sx = np.sum(f)
    Sy = np.sum(rawphase)
    Sxx = np.sum(f**2)
    Sxy = np.sum(f*rawphase)

    Delta = S*Sxx - Sx**2
    a = (Sxx*Sy - Sx*Sxy)/Delta
    b = (S*Sxy - Sx*Sy)/Delta

#  pl.figure()
#  pl.subplot(2,1,1)
#  pl.plot(f,rawphase,'b',f,(a + b*f), 'r')
#  pl.subplot(2,1,2)
#  pl.plot(f,np.angle(z),'r')
#  pl.show()

    # remove cable delay
    z = z * np.exp(-(1j)*(a + b*f))
    print(str(-b/(2*np.pi)))

#  pl.figure()
#  pl.plot(np.real(z),np.imag(z))
#  pl.show()

    # crude fix to hide divide-by-zero warning message
    warnings.simplefilter("ignore", RuntimeWarning)

    wc = 1.0 / nhbw # set the cut-off period to the numerical half-bandwidth
    k = np.linspace(-2*nhbw,2*nhbw,(4*nhbw + 1))
    print k.shape
    lpd2 = (1/np.pi)*( (2*wc*np.cos(wc*k) / k**2) + ( ((wc**2 / k) - (2 / k**3))*np.sin(wc*k) ) ) # 2nd-deriv with cutoff
    lpd2[2*nhbw] = ((1/(3*np.pi))* wc**3)
    hannwindow = 0.5 + 0.5*np.cos(np.pi*k/(2*nhbw))
    d2filt = hannwindow * lpd2

#  pl.figure()
#  pl.plot(k,d2filt,'.b')
#  pl.show()

    # crude fix to hide divide-by-zero warning message
    warnings.resetwarnings()

    d2phase = np.convolve(np.angle(z),d2filt,'valid') # Apply filter to phase angle

#  pl.figure()
#  pl.subplot(2,1,1)
#  pl.semilogy(f,(np.abs(z))**2,'b')
#  pl.subplot(2,1,2)
#  pl.plot(f[(2*nhbw):(len(f)-2*nhbw)],d2phase,'b',[f[0],f[len(f)-1]],[0,0], 'r')
#  pl.show()

    # Find upwards sloping zero-crossings
    resind = (len(k)-1)/2 + np.nonzero( np.logical_and( (d2phase[0:-1] < 0),(d2phase[1:len(d2phase)] > 0) ) )[0]
#    resind = resindf.view('int')
    f0guesses = f[resind].tolist() # extract resonance frequency guesses

#  pl.figure()
#  pl.plot(f,(np.abs(z))**2, 'b', f0guesses, (np.abs(z[resind]))**2, '*b')
#  pl.show()

    if plot==True:
        pl.figure(111)
        pl.plot(np.arange(z.size),np.abs(z)**2,'-b')
        pl.plot(resind,np.abs(z[resind])**2,'*y')

        pl.figure(222)
        good = np.zeros(0,dtype=int)
        bad = np.zeros(0,dtype=int)
        for k in range(resind.size):
            pl.figure(222)
            pl.clf()
            tempind = np.arange(resind[k]-3*nhbw,1+resind[k]+3*nhbw,1,dtype='int')
    #        tempindf = np.linspace(resind[k]-3*nhbw,resind[k]+3*nhbw,(1+6*nhbw),endpoint=True)
    #        tempind = tempindf.view('int')
            pl.plot(tempind,np.abs(z[tempind])**2)
            pl.figure(111)
            pl.plot(resind[k],np.abs(z[resind[k]])**2,'oy')
            s = raw_input('[Enter] to accept point, text+[Enter] to reject point: ')
            if s:
                bad = np.append(bad,resind[k])
                pl.plot(resind[k],np.abs(z[resind[k]])**2,'or')
            else:
                good = np.append(good,resind[k])
                pl.plot(resind[k],np.abs(z[resind[k]])**2,'og')
        pl.figure(222)
        pl.close()

        return good
    else:
        return (resind, f0guesses)
