import numpy as np
from numpy import pi
import pylab as pl
import scipy.optimize
import scipy.signal
import argparse
import string
import time
import phasematrix_fsw
import agilent_e4407B
import dsp_interface
import IPython

'''
Code to aid in calibration of IQ mixers.
'''

def measure_power(spec, f, ref, n=10, plot=False):
    '''
    Use the spectrum analyzer to measure the power at a specific frequency.

    Strictly speaking, this does not return the power at the specified
    frequency. Rather, it returns the maximum power in any of the bins in a
    frequency span of 100 kHz centered around the specified frequency. I have
    found that there are often small (10's to 100's of Hz) differences in the
    frequency of the tone measured by the E4407B, even when it is locked to the
    same frequency standard as the phase matrix and ROACH2. The approach used
    used here will work well as long as no other tones are present within the
    100 kHz span.
    
    Parameters
    ----------
    spec : instance of agilent_e4407B.AgilentE4407B
    f : number
        Frequency (in GHz) at which to measure
    n : number
        Number of data acquisitions over which to average
    plot : boolean (default to False)
        If True, make a simple plot of the measured spectrum

    Returns
    -------
    The power (in dB) measured for the frequency
    '''
    # Once you set frequency and span of the E4407B, it takes some time (1 - 2
    # seconds) before the data returned is valid. So only set the parameters if
    # they aren't already properly set.
    span = 10e3
    npts = 1001
    res_bw = 100
    f_now = spec.getCenterFrequency()
    span_now = spec.getSpanFrequency()
    ref_now = int(float(spec.ask('DISP:WIND:TRAC:Y:SCAL:RLEV?')))
    npts_now = int(spec.ask('SWEEP:POINTS?'))
    res_bw_now = float(spec.ask(':SENS:BAND:RES?'))
    if (f*1e9 != f_now or span != span_now or ref != ref_now or npts != npts_now or res_bw != res_bw_now):
        spec.setCenterFrequency(f*1e9)
        spec.setSpanFrequency(span)
        spec.write('DISP:WIND:TRAC:Y:SCAL:RLEV %d' % ref)
        spec.write('SWEEP:POINTS %d'%npts)
        spec.write(':SENS:BAND:RES %d'%res_bw)
        time.sleep(2.0)

    # If PCA N9030A, we let the analyzer do the averaging. Turn off averaging, turn it on, sleep, acquire a spectrum
    if string.find(spec.identify(), 'N9030A') > -1:
        sweep_time = float(spec.ask('SWEEP:TIME?'))
        spec.write('TRAC1:TYPE WRIT')
        spec.write('TRAC1:TYPE AVER')
        time.sleep(2*n*sweep_time)
        spectrum = spec.getSpectrum()
        spec_dBm = spectrum[1,:]
        spec.write('TRAC1:TYPE WRIT')
    else:
        sweep_time = float(spec.ask('SWEEP:TIME?'))
        spec_mW = None
        for k in xrange(n):
            time.sleep(sweep_time*1.5)
            spectrum = spec.getSpectrum()
            if spec_mW == None:
                spec_mW = np.zeros_like(spec)
            spec_mW[0,:] = spectrum[0,:]
            spec_mW[1,:] += 10**(spectrum[1,:]/10)
        spec_dBm = 10*np.log10(spec_mW[1,:]/n)

    if plot: pl.clf();pl.plot(spectrum[0,:], spec_dBm);pl.ylim([ref-100, ref])
    return np.amax(spec_dBm)

def set_dsp_and_measure_sideband(lo, dsp, spec, ch, ref, f_lo, f_rf, offset, IQ_rat):
    '''
    Set LO frequency (via phase matrix), frequency of I & Q input ports and
    offset (from 90 deg) between them (via the ROACH2), and measure the power
    in the image tone using the E4407B spectrum analyzer.
    
    This function is memoized, so that multiple calls using the same
    frequencies and offsets will always return the same power. This is
    necessary for the reliable operation of the algorithm to find the offset
    which minimizes the power in the image tone. See find_optimal_offset().
    
    Parameters
    ----------
    lo : instance of phasematrix_fsw.PhaseMatrix_fsw
    dsp : instance of dsp_interface.DSPInterface
    spec : instance of agilent_e4407B.AgilentE4407B
    f_lo : number
        Frequency (in GHz) to set the LO
    f_rf : number
        Frequency (in GHz) of the generated RF tone. The DSPInterface instances
        programs the ROACH2 to generate the appropriate I & Q tones.
    offset : number
        Offset from 90 deg (in degrees) between the I & Q output of the ROACH2

    Returns
    -------
    The power (in dB) measured for the sideband
    '''
    key = f_lo, f_rf, offset, IQ_rat
    #print 'set_dsp_and_measure_sideband', key
    if not (key in set_dsp_and_measure_sideband.memo):
        # print 'set_dsp_and_measure_sideband work', key
        lo.setFrequencyGHz(f_lo)
        
        dsp.write_channel(ch, 1, (f_rf - f_lo)*1e3, 0.5, IQ_rat, offset, 0.0, 0.0, 0.0)
        time.sleep(0.5)
        dsp.reset_tones()
        #time.sleep(1.0)

        f_im = f_lo - (f_rf - f_lo)
        pow_im = measure_power(spec, f_im, ref)
        set_dsp_and_measure_sideband.memo[key] = pow_im
    return set_dsp_and_measure_sideband.memo[key]

def set_dsp_and_measure_sideband_reset():
    '''Reset the memoization store for set_dsp_and_measure_sideband()'''
    set_dsp_and_measure_sideband.memo = {}

set_dsp_and_measure_sideband_reset()

def find_optimal_offset(lo, dsp, spec, ch, f_lo, f_rf, guess, IQ_rat):
    '''
    Use the E4407B to find the offset angle which minimizes the power in the
    (undesirable) image sideband.

    This routine uses Brent's method for finding a minimum value for a
    function. Numerical Recipies in C has a nice explanation of how this works.
    Note that the wikipedia page on Brent's method describes a root-finding
    algorithm, *not* the function minimization algorithm!

    The algorithm requires as input three x-values (a, b, c) which "bracket"
    the minimum. The means that both f(a) and f(c) are greater than f(b). To
    find initial bracketing algorithms, another scipy function is used.

    There is a subtle point worth mentioning here, which is a consequence of
    the fact that we aren't really minimizing a mathematical function, but
    rather trying to minimize a measured (and therefore noisy) value. It may
    happen that if we measure the sideband power for two different offset
    values which are both close to the optimal offset, sometimes one offset
    will have lower power, and sometimes the other will. This causes problems
    for the bracket() routine which attempts to find initial bracketing values,
    and can also cause minimize_scalar() to have difficulties (the first thing
    that minimize_scalar() does is to evaluate the function at a, b, and c and
    verify that they are a valid bracket). To avoid this problem,
    set_dsp_and_measure_sideband() remembers the values that it has already
    calculated (this is termed "memoization"). This also aids performance,
    since the measurements are relatively slow.
    
    Parameters
    ----------
    lo : instance of phasematrix_fsw.PhaseMatrix_fsw
    dsp : instance of dsp_interface.DSPInterface
    spec : instance of agilent_e4407B.AgilentE4407B
    f_lo : number
        Frequency (in GHz) to set the LO
    f_rf : number
        Frequency (in GHz) of the generated RF tone.

    Returns
    -------
    The optimal phase offset (in degrees)
    '''
    set_dsp_and_measure_sideband_reset()
    def func1(offset):
        return set_dsp_and_measure_sideband(lo, dsp, spec, ch, -20, f_lo, f_rf, offset, IQ_rat)

    if guess == 0.0:
        ans = scipy.optimize.bracket(func1, 0.0, 2.0, grow_limit=4.0)
    else:
        ans = scipy.optimize.bracket(func1, guess, guess + 0.5, grow_limit=2.0)
    # print 'bracket', ans
    
    (a,b,c) = (ans[0], ans[1], ans[2])

    pow_im = int(np.amax(np.array([ans[3], ans[4], ans[5]])))
    # print 'pow_im', pow_im
    def func2(offset):
        return set_dsp_and_measure_sideband(lo, dsp, spec, ch, pow_im + 10, f_lo, f_rf, offset, IQ_rat)

    if guess == 0.0:
        (offset, pow_im) = minimize_scalar(func2, (a, b, c), reltol=0.00001, abstol=0.1)
    else:
        (offset, pow_im) = minimize_scalar(func2, (a, b, c), reltol=0.00001, abstol=0.01)
        
    return (offset, pow_im)

def find_optimal_amp_ratio(lo, dsp, spec, ch, f_lo, f_rf, guess, offset):
    '''
    Use the E4407B to find the relative IQ amplitude which minimizes the power
    in the (undesirable) image sideband. Assumes a fixed offset angle. See
    comments in find_optimal_offset() for more information about thow this
    works.
    
    Parameters
    ----------
    lo : instance of phasematrix_fsw.PhaseMatrix_fsw
    dsp : instance of dsp_interface.DSPInterface
    spec : instance of agilent_e4407B.AgilentE4407B
    f_lo : number
        Frequency (in GHz) to set the LO
    f_rf : number
        Frequency (in GHz) of the generated RF tone.
    offset : number
        Offset angle (in deg) to use

    Returns
    -------
    The optimal phase offset (in degrees)
    '''
    set_dsp_and_measure_sideband_reset()
    def func1(IQ_rat):
        out = set_dsp_and_measure_sideband(lo, dsp, spec, ch, -20, f_lo, f_rf, offset, IQ_rat)
        return out

    if guess == 1.0:
        ans = scipy.optimize.bracket(func1, 1.00, 1.02, grow_limit=4.0)
    else:
        ans = scipy.optimize.bracket(func1, guess, guess + 0.001, grow_limit=2.0)
    print 'bracket', ans
    
    (a,b,c) = (ans[0], ans[1], ans[2])

    pow_im = int(np.amax(np.array([ans[3], ans[4], ans[5]])))
    print 'pow_im', pow_im
    def func2(IQ_rat):
        return set_dsp_and_measure_sideband(lo, dsp, spec, ch, pow_im + 10, f_lo, f_rf, offset, IQ_rat)

    if guess == 1.0:
        ans = minimize_scalar(func2, (a, b, c), reltol=0.0000001, abstol=0.001)
    else:
        ans = minimize_scalar(func2, (a, b, c), reltol=0.0000001, abstol=0.0001)
        
    offset = ans.x
    pow_im = ans.fun
    return (offset, pow_im)

def find_optimal_offset_and_amp_ratio(lo, dsp, spec, ch, f_lo, f_rf, guess):
    '''
    Use the E4407B to find the offset angle and IQ ration which minimize the power in the
    (undesirable) image sideband.

    Uses Neldor-Mead simplex algorithm.
    
    Parameters
    ----------
    lo : instance of phasematrix_fsw.PhaseMatrix_fsw
    dsp : instance of dsp_interface.DSPInterface
    spec : instance of agilent_e4407B.AgilentE4407B
    f_lo : number
        Frequency (in GHz) to set the LO
    f_rf : number
        Frequency (in GHz) of the generated RF tone.

    Returns
    -------
    The optimal phase offset (in degrees)
    '''
    set_dsp_and_measure_sideband_reset()
    
    initial_simplex = np.transpose([ [guess[0], guess[1] - 0.001],
                        [guess[0] - 0.5, guess[1]],
                        [guess[0] + 0.5, guess[1]] ])
                

    def func2(x):
        (offset, IQ_rat) = x
        return set_dsp_and_measure_sideband(lo, dsp, spec, ch, -30, f_lo, f_rf, offset, IQ_rat)

    print initial_simplex
    #ans = scipy.optimize.minimize(func2, guess, method='nelder-mead', options={'initial_simplex':initial_simplex, 'fatol':1.0})
    ans = scipy.optimize.optimize._minimize_neldermead(func2, guess, initial_simplex=initial_simplex)
        
    print 'minimize', ans
    return ans
    #offset = ans.x
    #pow_im = ans.fun
    #return (offset, pow_im)

'''
This is bit ugly, and prone to breaking on scipy upgrades. But it is the
simplest way I can think of to accomplish what I need.

The 'tol' parameter for call to minimize_scalar is a *relative* tolerance, not
an absolute tolerance. I would prefer an absolute tolerance here, particularly
for the offset angle optimization. If you look at the source code you see that
an absolute tolerance is supported, but it can't be set by client code. So I'm
writing my own interface that allows the absolute tolerance to be set.
'''
def minimize_scalar(func, brack, reltol, abstol):
    import scipy.optimize.optimize
    brent = scipy.optimize.optimize.Brent(func=func, args=(), tol=reltol, full_output=True, maxiter=500)
    brent._mintol = abstol
    brent.set_bracket(brack)
    brent.optimize()
    x, fval, nit, nfev = brent.get_result(full_output=True)
    return (x, fval)
    

def optimize_image_power(lo, dsp, spec, f_lo, f_rf):
    (iq_rat_0, _) = find_optimal_amp_ratio(lo, dsp, spec, 0, f_lo, f_rf, 1.0, 0.0)
    (offset_0, _) = find_optimal_offset(lo, dsp, spec, 0, f_lo, f_rf, 0.0, iq_rat_0)
    
    (iq_rat, _) = find_optimal_amp_ratio(lo, dsp, spec, 0, f_lo, f_rf, iq_rat_0, offset_0)
    (offset, pow_im_opt) = find_optimal_offset(lo, dsp, spec, 0, f_lo, f_rf, offset_0, iq_rat)
    return (iq_rat, offset, pow_im_opt)


def calibrate_single_point(lo, dsp, spec, f_lo, f_rf):
    (offset, pow_im_opt) = find_optimal_offset(lo, dsp, spec, 0, f_lo, f_rf, 0.0, 1.0)

    # now measure lo, sideband, rf power at optimal offset
    lo.setFrequencyGHz(f_lo)
    dsp.write_channel(0, 1, (f_rf - f_lo)*1e3, 0.5, 1.0, offset, 0.0, 0.0, 0.0)
    time.sleep(0.5)
    dsp.reset_tones()
    time.sleep(1.0)

    f_im = f_lo - (f_rf - f_lo)
    pow_rf = measure_power(spec, f_rf, 0)
    pow_lo = measure_power(spec, f_lo, pow_rf + 10)
    pow_im = measure_power(spec, f_im, pow_im_opt + 10)

    print('calibrate_single_point: %.3f GHz %.3f GHz %.2f deg %.1f dBm %.1f dBm %.1f dBm' % (f_lo, f_rf, offset, pow_rf, pow_lo, pow_im))
    return (offset, pow_rf, pow_lo, pow_im)


def calibrate_offset(lo, dsp, spec, f_lo, fiq_max, df, fname=None):
    '''
    Use the E4407B to perform a full calibration for a particular LO frequency.

    Parameters
    ----------
    lo : instance of phasematrix_fsw.PhaseMatrix_fsw
    dsp : instance of dsp_interface.DSPInterface
    spec : instance of agilent_e4407B.AgilentE4407B
    f_lo : number
        Frequency (in GHz) to set the LO
    fiq_max : number
        Maximum offset from LO
    df : number
        Frequency resolution (in GHz) of the calibration
    fname : string
        If supplied, the calibration will be saved to this filename

    Returns
    -------
    A tuple containing the following elements:
    f_rfs : array
        The RF frequencies (in GHz) at which the calibration was performed
    offsets : array
        The optimal offset phase (in degrees) at each frequency
    pow_im : array
        The power in the image tone (in dBm) at each frequency
    pow_lo : array
        The power in the LO tone (in dBm) at each frequency
    pow_rf : array
        The power in the RF tone itself (in dBm) at each frequency
    '''
    offs = np.arange(0, (((1000*fiq_max) / int(df*1000))*int(df*1000) + 1) / 1000.0, df)
    offs = np.concatenate(([0.005], offs[1:], [fiq_max]))
    offs = np.concatenate((-offs[::-1], offs))
    f_rfs = f_lo + offs
    print f_rfs
    
    offsets = np.zeros_like(f_rfs)
    pow_im = np.zeros_like(f_rfs)
    pow_lo = np.zeros_like(f_rfs)
    pow_rf = np.zeros_like(f_rfs)
    for k in xrange(len(offsets)):
        (offsets[k], pow_rf[k], pow_lo[k], pow_im[k]) = calibrate_single_point(lo, dsp, spec, f_lo, f_rfs[k])

        if fname != None:
            np.savez('%s.%d' % (fname, k), f_lo=f_lo, f_rfs=f_rfs, offsets=offsets, pow_im=pow_im, pow_lo=pow_lo, pow_rf=pow_rf)
        
    return f_rfs, offsets, pow_im, pow_lo, pow_rf

def calibrate_offset_amp(lo, dsp, spec, f_lo, fiq_max, df, fname=None):
    '''
    Use the E4407B to perform a full calibration for a particular LO frequency.
    Calibrates both offset and relative amplitude

    Parameters
    ----------
    lo : instance of phasematrix_fsw.PhaseMatrix_fsw
    dsp : instance of dsp_interface.DSPInterface
    spec : instance of agilent_e4407B.AgilentE4407B
    f_lo : number
        Frequency (in GHz) to set the LO
    fiq_max : number
        Maximum offset from LO (in GHz)
    df : number
        Frequency resolution (in GHz) of the calibration
    fname : string
        If supplied, the calibration will be saved to this filename

    Returns
    -------
    A tuple containing the following elements:
    f_rfs : array
        The RF frequencies (in GHz) at which the calibration was performed
    offsets : array
        The optimal offset phase (in degrees) at each frequency
    pow_im : array
        The power in the image tone (in dBm) at each frequency
    pow_lo : array
        The power in the LO tone (in dBm) at each frequency
    pow_rf : array
        The power in the RF tone itself (in dBm) at each frequency
    '''
    offs = np.arange(0, (((1000*fiq_max) / int(df*1000))*int(df*1000) + 1) / 1000.0, df)
    offs = np.concatenate(([0.005], offs[1:], [fiq_max]))
    offs = np.concatenate((-offs[::-1], offs))
    f_rfs = f_lo + offs
    print f_rfs
    
    offsets = np.zeros_like(f_rfs)
    iq_rats = np.zeros_like(f_rfs)
    pow_im = np.zeros_like(f_rfs)
    pow_lo = np.zeros_like(f_rfs)
    pow_rf = np.zeros_like(f_rfs)
    for k in xrange(len(offsets)):
        f_rf = f_rfs[k]

        (iq_rats[k], offsets[k], pow_im_opt) = optimize_image_power(lo, dsp, spec, f_lo, f_rf)

        # now measure lo, sideband, rf power at optimal offset
        lo.setFrequencyGHz(f_lo)
        dsp.write_channel(0, (f_rf - f_lo)*1e3, 0.5, iq_rats[k], offsets[k], 0.0, 0.0, 0.0)
        time.sleep(0.5)
        dsp.reset_tones()
        time.sleep(1.0)

        f_im = f_lo - (f_rf - f_lo)
        pow_rf[k] = measure_power(spec, f_rf, 0)
        pow_lo[k] = measure_power(spec, f_lo, pow_rf[k]+10)
        pow_im[k] = measure_power(spec, f_im, pow_im_opt+10)

        if fname != None:
            np.savez('%s.%d' % (fname, k), f_lo=f_lo, f_rfs=f_rfs,
                     offsets=offsets, iq_rats=iq_rats, pow_im=pow_im,
                     pow_lo=pow_lo, pow_rf=pow_rf, ref_amp=0.5)
    
    if fname != None:
        np.savez(fname, f_lo=f_lo, f_rfs=f_rfs, offsets=offsets,
                 pow_im=pow_im, pow_lo=pow_lo, pow_rf=pow_rf, ref_amp=0.5)
            
    return f_rfs, offsets, iq_rats, pow_im, pow_lo, pow_rf

def load_calibration1(fname):
    '''
    Load calibration data acquired using the E4407B.

    Parameters
    ----------
    fname : string
        Name of the file containing the calibration

    Returns
    -------
    A tuple containing the following elements:
    f_lo : array
        The LO frequency (in GHz) at which the calibration was performed
    f_rfs : array
        The RF frequencies (in GHz) at which the calibration was performed
    offsets : array
        The optimal offset phase (in degrees) at each frequency
    pow_im : array
        The power in the image tone (in dBm) at each frequency
    pow_lo : array
        The power in the LO tone (in dBm) at each frequency
    pow_rf : array
        The power in the RF tone itself (in dBm) at each frequency
    '''

    # First load data for the calibration
    d = np.load(fname)
    if 'f_lo' in d:
        f_los=d['f_lo']
    else:
        f_los=d['f_los']
    if 'f_rfs' in d:
        f_rfs=d['f_rfs']
        f_iqs=f_rfs - f_los
    else:
        f_iqs=d['f_iqs']
    offsets=d['offsets']
    pow_im=d['pow_im']
    pow_lo=d['pow_lo']
    pow_rf=d['pow_rf']
    amp=0.125

    # Now build a calibration function
    if 'f_los' in d:
        #
        # First we figure out the offset angles
        #
        
        # The simplest thing to do would be to use scipy.interpolate.interp2d.
        # I am not doing this because for value outside the interpolation
        # domain, I need a linear extrapolation (this is an issue because
        # calibrations might only extend to 120 Mhz, but we could need to deal
        # with tones between 120 and 128 MHz). interp2d does not support this.
        #
        # The assumptions made about structure of the data as the following:
        #
        # 1. As the LO changes, the optimal phase correction shifts by the same
        # amount for each f_iq value. I.e., in a plot of offset vs f_iq, plots
        # for different f_lo values are identical, just shifted up or down.
        # 
        # 2. The offset is well-approximated by one linear function for
        # positive f_iq, and another for negative f_iq.
        
        # Find overall shift amount for each LO, and build a function to
        # interpolate for intermediate LOs. For LO outside the domain, use
        # best-fit 3rd order polynomial (this choice seems to work well for
        # value not too far away from LO range 5.0 GHz - 6.0 GHz).
        offset_mean = np.mean(offsets, 0)
        p = np.polyfit(f_los, np.mean(offsets,0), 3)
        shift_offset_interp = scipy.interpolate.interp1d(f_los, offset_mean, kind='linear')
        def shift_offset(f_lo):
            if f_lo < f_los[0] or f_lo > f_los[-1]:
                return np.polyval(p, f_lo)
            else:
                return shift_offset_interp(f_lo)

        # Now find the "typical" dependence on f_iq
        offsets_adj = np.zeros_like(offsets)
        for k in xrange(len(f_los)):
            offsets_adj[:,k] = offsets[:,k] - offset_mean[k]
        offsets_avg = np.mean(offsets_adj, 1)

        # Do separate fits on the positive and negative frequencies
        p_up = np.polyfit(f_iqs[f_iqs > 0], offsets_avg[f_iqs > 0], 1)
        p_down = np.polyfit(f_iqs[f_iqs < 0], offsets_avg[f_iqs < 0], 1)
        def calib_offset(f_lo, f_iq):
            if hasattr(f_iq, "__len__"):
                out = np.zeros_like(f_iq)
                for k in xrange(len(f_iq)):
                    out[k] = calib_offset(f_lo, f_iq[k])
                return out
            else:
                if f_iq > 0:
                    return shift_offset(f_lo) + np.polyval(p_up, f_iq)
                else:
                    return shift_offset(f_lo) + np.polyval(p_down, f_iq)

        #
        # Now we figure out the power in the RF tone. The approach is similar
        # to the above, but with two differences. First, the LO dependence is
        # handle via linear interpolation with values outside the domain equal
        # to the edge values. Second, we fit the iq dependence to a 2nd order
        # polynomial rather than interpolating (this seems to work *very* well
        # in practice).
        #
        pow_rf_mean = np.mean(pow_rf, 0)
        shift_pow_rf_interp = scipy.interpolate.interp1d(f_los, pow_rf_mean, kind='linear') #, fill_value=(pow_rf_mean[0], pow_rf_mean[-1]))
        def shift_pow_rf(f_lo):
            if f_lo < f_los[0]:
                return pow_rf_mean[0]
            elif f_lo > f_los[-1]:
                return pow_rf_mean[-1]
            else:
                return shift_pow_rf_interp(f_lo)

        pow_rf_adj = np.zeros_like(pow_rf)
        for k in xrange(len(f_los)):
            pow_rf_adj[:,k] = pow_rf[:,k] - pow_rf_mean[k]
        pow_rf_avg = np.mean(pow_rf_adj, 1)
        p_rf = np.polyfit(f_iqs, pow_rf_avg, 2)
        def calib_amp(f_lo, f_iq, pow_rf):
            if hasattr(f_iq, "__len__"):
                out = np.zeros_like(f_iq)
                for k in xrange(len(f_iq)):
                    out[k] = calib_pow_rf(f_lo, f_iq[k], pow_rf)
                return out
            else:
                pow_rf_c = shift_pow_rf(f_lo) + np.polyval(p_rf, f_iq)
                return amp*10**((pow_rf - pow_rf_c)/20), pow_rf_c

    else:
        calib_offset = None
        calib_pow_rf = None
    
    return (calib_offset, calib_amp, f_los, f_iqs)

def load_calibration2(fname):
    '''
    Load calibration data acquired using the E4407B. For new-style 128-channel calibration.

    Parameters
    ----------
    fname : string
        Name of the file containing the calibration

    Returns
    -------
    A tuple containing the following elements:
    calib_offset : function
        A function of two arguments (f_lo and f_iq) that returns the IQ phase
        offset angle at which the image tone is minimized
    calib_amp : function
        A function of three arguments (target_pow, f_lo,  and f_iq) that returns
        a tuple containin amplitude required to achieve target_pow (in dBm), and
        the measured RF power during the calibration run.
    f_los : array
        The LO frequencies at which the calibration was performed
    f_iq :
        The IQ offset frequencies at which the calibration was performed
    '''

    #
    # First load data for the calibration
    #
    data = np.load(fname)
    f_los=data['f_los']
    f_iq=data['f_iq']
    offsets=data['offsets']
    pow_rf=data['pow_rf']
    pow_lo=data['pow_lo']
    pow_im=data['pow_im']
    offsets_full=data['offsets_full']
    pow_rf_full=data['pow_rf_full']
    pow_lo_full=data['pow_lo_full']
    pow_im_full=data['pow_im_full']
    amp=data['amp']
    
    # 
    # Now create the calibration. The calibration returns two functions: one
    # that gives the offset angle, the other for the power of the RF signal. For
    # the offset, we assume that the "shape" of the calibration vs IQ frequency
    # is independent of LO frequency, with an overall linear shift dependent on
    # the LO frequency. For the RF power we assume that this value depends only
    # on the IQ frequency.
    # 
    # The data include one "full" sweep of IQ frequency at the central LO
    # value, plus measurements of offset and power at a single IQ frequency for
    # all LO values.

    print f_iq.shape, offsets_full.shape, f_los.shape, offsets.shape, pow_rf.shape
    interp_offset_iq = scipy.interpolate.interp1d(f_iq, offsets_full, kind='linear')
    interp_offset_lo = scipy.interpolate.interp1d(f_los, offsets, kind='linear')

    def calib_offset(f_lo, f_iq):
        return interp_offset_iq(f_iq) + (interp_offset_lo(f_lo) - interp_offset_lo(f_los[len(f_los)/2]))

    interp_pow_iq = scipy.interpolate.interp1d(f_iq, pow_rf_full, kind='linear')
    interp_pow_lo = scipy.interpolate.interp1d(f_los, pow_rf, kind='linear')

    def calib_amp(f_lo, f_iq, pow_rf):
        pow_rf_c = interp_pow_iq(f_iq) + (interp_pow_lo(f_lo) - interp_pow_lo(f_los[len(f_los)/2])) 
        return amp*10**((pow_rf - pow_rf_c)/20), pow_rf_c

    return calib_offset, calib_amp, f_los, f_iq


def load_calibration3(fname):
    '''
    Load calibration data, acquired at a single lo

    Parameters
    ----------
    fname : string
        Name of the file containing the calibration

    Returns
    -------
    A tuple containing the following elements:
    calib_offset : function
        A function of one argument (f_iq) that returns the IQ phase
        offset angle at which the image tone is minimized
    calib_amp : function
        A function of two arguments (target_pow and f_iq) that returns
        a tuple containin amplitude required to achieve target_pow (in dBm), and
        the measured RF power during the calibration run.
    f_lo : array
        The LO frequency at which the calibration was performed
    f_iq :
        The IQ offset frequencies at which the calibration was performed
    '''

    #
    # First load data for the calibration
    #
    data = np.load(fname)
    f_lo = data['f_lo']
    f_rfs = data['f_rfs']
    offsets = data['offsets']
    pow_rf = data['pow_rf']
    pow_lo = data['pow_lo']
    pow_im = data['pow_im']
    amp = data['ref_amp']

    f_iqs = f_rfs - f_lo
    
    # 
    # Now create the calibration. The calibration returns two functions: one
    # that gives the offset angle, the other for the power of the RF signal.
    #
    print f_iqs.shape, offsets.shape, pow_rf.shape
    interp_offset_iq = scipy.interpolate.interp1d(f_iqs, offsets, kind='linear')

    interp_pow_iq = scipy.interpolate.interp1d(f_iqs, pow_rf, kind='linear')

    def calib_offset(f_lo_in, f_iq):
        if f_lo_in != f_lo:
            raise Exception("Invalid lo value. Must be %f but was %f"
                            % (f_lo, f_lo_in))
        return interp_offset_iq(f_iq)

    def calib_amp(f_lo_in, f_iq, pow_rf):
        if f_lo_in != f_lo:
            raise Exception("Invalid lo value. Must be %f but was %f"
                            % (f_lo, f_lo_in))
        pow_rf_c = interp_pow_iq(f_iq)
        return amp*10**((pow_rf - pow_rf_c)/20), pow_rf_c

    def calib_rf(f_lo_in, f_iq, amp_in):
        if f_lo_in != f_lo:
            raise Exception("Invalid lo value. Must be %f but was %f"
                            % (f_lo, f_lo_in))
        pow_rf_c = interp_pow_iq(f_iq)
        return pow_rf_c + 20*np.log10(amp_in/amp)

    return calib_offset, calib_amp, f_lo, f_iqs
    
def load_calibration(fname):
    data = np.load(fname)
    if 'offsets_full' in data.keys():
        return load_calibration2(fname);
    if 'ref_amp' in data.keys():
        return load_calibration3(fname);
    else:
        return load_calibration1(fname);

def plot_calibration(f_lo, f_rfs, offsets, pow_im, pow_lo, pow_rf, rel=False, offset=0.0):
    # summary plots
    if rel:
        f_x = (f_rfs - f_lo)*1e3
        xlabel = 'Frequency Offset (MHz)'
    else:
        f_x = f_rfs*1e3
        xlabel = 'RF Frequency (MHz)'
            
    pl.subplot(1,2,1)
    pl.plot(f_x, offsets + offset, '.-', label='%2.1f'%f_lo)
    pl.xlabel(xlabel)
    pl.ylabel('Optimal Phase Correction (deg)')
    pl.legend()
    pl.subplot(1,2,2)
    pl.plot(f_x, pow_im, '.-', label='image')
    pl.plot(f_x, pow_lo, '.-', label='lo')
    pl.plot(f_x, pow_rf, '.-', label='rf')
    pl.xlabel(xlabel)
    pl.ylabel('Power (dBm)')
    pl.legend()

def plot_calibration_lo_range(fname):
    data = np.load(fname)
    f_los=data['f_los']
    f_iq=data['f_iq']
    offsets=data['offsets']
    pow_rf=data['pow_rf']
    pow_lo=data['pow_lo']
    pow_im=data['pow_im']
    offsets_full=data['offsets_full']
    pow_rf_full=data['pow_rf_full']
    pow_lo_full=data['pow_lo_full']
    pow_im_full=data['pow_im_full']

    pl.subplot(2,2,1)
    pl.plot(f_iq, offsets_full, '.-')
    pl.xlabel('IQ Frequency (GHz)')
    pl.ylabel('Optimal Phase Correction (deg)')
    pl.subplot(2,2,2)
    pl.plot(f_iq, pow_im_full, '.-', label='image')
    pl.plot(f_iq, pow_lo_full, '.-', label='lo')
    pl.plot(f_iq, pow_rf_full, '.-', label='rf')
    pl.xlabel('IQ Frequency (GHz)')
    pl.ylabel('Power (dBm)')
    pl.legend()
    pl.subplot(2,2,3)
    pl.plot(f_los, offsets, '.-')
    pl.subplot(2,2,4)
    pl.plot(f_los, pow_im, '.-', label='image')
    pl.plot(f_los, pow_lo, '.-', label='lo')
    pl.plot(f_los, pow_rf, '.-', label='rf')

def calibrate_lo_range(lo, dsp, spec, f_los, fiq_max, df):
    # assumption is that only need to do one "full" calibration at single LO.
    # Then can check one offset at other LOs to get LO dependence
    f_lo_main = f_los[len(f_los)/2]
    (f_rfs, offsets_full, pow_im_full, pow_lo_full, pow_rf_full) = calibrate_offset(lo, dsp, spec, f_lo_main, fiq_max, df, 'calib.11.partial')

    # Now check an offset
    f_iq = f_rfs[len(f_rfs)/2+1] - f_lo_main
    offsets = np.zeros_like(f_los)
    pow_rf = np.zeros_like(f_los)
    pow_lo = np.zeros_like(f_los)
    pow_im = np.zeros_like(f_los)
    for k in xrange(len(f_los)):
        f_lo = f_los[k]
        f_rf = f_lo + f_iq
        (offsets[k], pow_im_opt) = find_optimal_offset(lo, dsp, spec, 0, f_lo, f_rf, 1.0)
        print 'calibrate pow_im_opt', pow_im_opt

        # now measure lo, sideband, rf power at optimal offset
        lo.setFrequencyGHz(f_lo)
        dsp.write_channel(0, (f_rf - f_lo)*1e3, 0.5, 1.0, offsets[k], 0.0, 0.0, 0.0)
        time.sleep(0.5)
        dsp.reset_tones()
        time.sleep(1.0)

        f_im = f_lo - (f_rf - f_lo)
        pow_rf[k] = measure_power(spec, f_rf, 0)
        pow_lo[k] = measure_power(spec, f_lo, pow_rf[k]+10)
        pow_im[k] = measure_power(spec, f_im, pow_im_opt+10)

    fname =('calib.11.npz')
    np.savez(fname, f_los=f_los, f_iq=f_rfs-f_lo_main,
             offsets=offsets, pow_rf=pow_rf, pow_lo=pow_lo, pow_im=pow_im,
             offsets_full=offsets_full, pow_rf_full=pow_rf_full, pow_lo_full=pow_lo_full, pow_im_full=pow_im_full, amp=0.5)

    return fname
    
#dsp = dsp_interface.R2_128Channel('dsp1')
#spec = agilent_e4407B.AgilentE4407B(17)
#lo = phasematrix_fsw.PhaseMatrix_fsw(port='phasematrix1')
#find_optimal_offset(lo, dsp, spec, 0, 5.0, 5.05, 1.000)
#find_optimal_amp_ratio(lo, dsp, spec, 0, 5.0, 5.05, -4.92)

'''
rat = np.linspace(0.80, 0.82, 11)
pows = np.zeros_like(rat)
for k in xrange(len(rat)):
    pows[k] = set_dsp_and_measure_sideband(lo, dsp, spec, 0, -30, 5.0, 4.75, 16.62, rat[k])
pl.plot(rat, pows)
'''

'''
f_los = np.array([4.5, 5.0, 5.25, 5.75])
for k in xrange(len(f_los)):
    fname =('calib.%5.3f.9.npz' % (f_los[k])) 
    (f_rfs, offsets, pow_im, pow_lo, pow_rf) = calibrate_offset(lo, dsp, spec, f_los[k], 0.255, 0.005, fname)
'''

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Calibrate IQ upmix')
    parser.add_argument('-i',
                        dest='interactive',
                        action='store_true',
                        help='Enter interactive mode at end of script')
    args = parser.parse_args()
    if args.interactive:
        pl.ion()
    
    import keysight_n9030a
    dsp = dsp_interface.get_dsp('dsp1')
    spec = keysight_n9030a.KeysightN9030A(pad=17)
    lo2 = phasematrix_fsw.PhaseMatrix_fsw(port='phasematrix2')


    # lo = phasematrix_fsw.PhaseMatrix_fsw(port='phasematrix1')
    # spec = agilent_e4407B.AgilentE4407B(17)

    #find_optimal_offset(lo2, dsp, spec, 0, 5.220, 5.240, 0, 1.0)
    #(f_rfs, offsets, pow_im, pow_lo, pow_rf) = calibrate_offset(
    #    lo2, dsp, spec, 5.220, 0.249, 0.010, fname='calib.5220.npz')
    f_lo = 5.727
    (f_rfs, offsets, pow_im, pow_lo, pow_rf) = calibrate_offset(
        lo2, dsp, spec, f_lo, 0.249, 0.005, fname='calib.5727')

    plot_calibration(f_lo, f_rfs, offsets, pow_im, pow_lo, pow_rf)

    ''' This is for full phase calibration
    #fname = calibrate_lo_range(lo, dsp, spec, np.linspace(4.0, 6.0, 81), 0.255, 0.005)
    fname = calibrate_lo_range(lo, dsp, spec, np.array([5.110, 5.359, 5.614, 5.862]), 0.255, 0.005)
    fname = 'calib.11.npz'
    pl.clf();plot_calibration_lo_range(fname)
    '''
    
    #find_optimal_offset(lo, dsp, spec, 0, 5.0, 5.05, 1.000)
    #find_optimal_amp_ratio(lo, dsp, spec, 0, 5.0, 5.05, -2.3275)

    #(rat1, _) = find_optimal_amp_ratio(lo, dsp, spec, 0, 5.0, 5.010, 1.0, 0.0)
    #(off1, _) = find_optimal_offset(lo, dsp, spec, 0, 5.0, 5.010, 0.0, rat1)
    #(rat2, _) = find_optimal_amp_ratio(lo, dsp, spec, 0, 5.0, 5.010, rat1, off1)
    #(off2, _) = find_optimal_offset(lo, dsp, spec, 0, 5.0, 5.010, off1, rat2)

    #(f_rfs1, offsets1, iq_rats1, pow_im1, pow_lo1, pow_rf1) = calibrate_offset_amp(lo, dsp, spec, 4.5, 0.240, 0.2, 'calib.12.1')
    #(f_rfs2, offsets2, iq_rats2, pow_im2, pow_lo2, pow_rf2) = calibrate_offset_amp(lo, dsp, spec, 5.0, 0.240, 0.2, 'calib.12.2')
    #(f_rfs3, offsets3, iq_rats3, pow_im3, pow_lo3, pow_rf3) = calibrate_offset_amp(lo, dsp, spec, 5.5, 0.240, 0.2, 'calib.12.3')

    '''
    lo2.setFrequencyGHz(3.0)
    lo.setPowerdBm(8)
    lo_vals = np.linspace(4,6,21)
    for k in xrange(len(lo_vals)):
        calibrate_offset_amp(lo, dsp, spec, lo_vals[k], 0.255, 0.080, 'calib.14.%d' % k)
    '''

    #lo2.setFrequencyGHz(3.0)
    #lo.setPowerdBm(8)
    #calibrate_offset_amp(lo, dsp, spec, 5.0, 0.255, 0.040, 'calib.15.8')
    #lo.setPowerdBm(10)
    #calibrate_offset_amp(lo, dsp, spec, 5.0, 0.255, 0.040, 'calib.15.10')
    #lo.setPowerdBm(8)

    #find_optimal_offset_and_amp_ratio(lo, dsp, spec, 0, 5.0, 5.1, (0,1.0))

    # check calibration stability over a day or so

    if args.interactive:
        IPython.embed()
    else:
        pl.show()

#http://www.keysight.com/upload/cmc_upload/All/MXA_Sweep.c

