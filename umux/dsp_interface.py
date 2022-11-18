from abc import ABCMeta, abstractmethod, abstractproperty
import socket, struct, time, string, subprocess

import numpy as np

from corr import katcp_wrapper

import roach2_data as r2

import qdr

import roach2_1chan
import roach2_32chan

#
# Supported types of firmware
# 
FW_UNKNOWN = 0
FW_128_CHAN = 1
FW_32_CHAN = 2
FW_32_CHAN_FULL = 3
FW_16_CHAN = 4
FW_16_CHAN_FULL = 5
FW_AC_BIAS = 6
FW_32_PFB = 7
FW_128_PFB = 8


FW_TYPES = [FW_UNKNOWN, FW_128_CHAN, FW_32_CHAN, FW_32_CHAN_FULL, FW_16_CHAN, FW_16_CHAN_FULL, FW_AC_BIAS, FW_32_PFB, FW_128_PFB]
FW_DESCS = ['',
            '128 Channel',
            '32 Channel',
            '32 Channel Full Bandwidth',
            '16 Channel',
            '16 Channel Full Bandwidth',
            'AC Bias', 
            '32 Channel PFB',
            '128 Channel PFB']

def read_firmware_type(dsp_name):
    '''Try to figure out what type of firmware is running on the roach.'''
    fpga = get_fpga(dsp_name)
    time.sleep(0.1)

    try:
        ver = fpga.read_int('firmware_version_major')
        if (ver == 11):
            return FW_16_CHAN_FULL
        elif (ver == 13):
            return FW_32_CHAN_FULL
        elif (ver == 22):
            return FW_32_PFB
        elif (ver == 14):
            return FW_128_CHAN
        elif (ver == 23):
            return FW_128_PFB
    except:
        pass
    
    try:
        fpga.read_int('bin_mix_enable')
        return FW_128_CHAN
    except:
        pass

    try:
        fpga.read_int('DDC_chan31_k')
        return FW_32_CHAN
    except:
        pass

    try:
        fpga.read_int('DDC_chan15_k')
        return FW_16_CHAN
    except:
        pass

    try:
        fpga.read_int('DDC_chan0_k')
        return FW_AC_BIAS
    except:
        pass

    return FW_UNKNOWN


def get_dsp(dsp_name, fw_type=None):
    if fw_type is None:
        fw_type = read_firmware_type(dsp_name)
    elif fw_type == FW_128_CHAN:
        return R2_128Channel(dsp_name)
    elif fw_type == FW_32_CHAN:
        return R2_32Channel(dsp_name)
    elif fw_type == FW_32_CHAN_FULL:
        return R2_32Channel_Full(dsp_name)
    elif fw_type == FW_16_CHAN:
        return R2_16Channel(dsp_name)
    elif fw_type == FW_16_CHAN_FULL:
        return R2_16Channel_Full(dsp_name)
    elif fw_type == FW_AC_BIAS:
        return R2_ACBias(dsp_name)
    elif fw_type == FW_32_PFB:
        return R2_32ChannelPFB(dsp_name)
    elif fw_type == FW_128_PFB:
        return R2_128ChannelPFB(dsp_name)
    else:
        raise Exception('Unknown firmware type!')


def get_fpga(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    katcp_ip   = config['%s.katcp.ip'   % dsp_name]
    katcp_port = config['%s.katcp.port' % dsp_name]
    fpga = katcp_wrapper.FpgaClient(katcp_ip, katcp_port)
    time.sleep(0.1)
    return fpga


def get_udp_config(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    udp_dest_ip       = config['%s.udp.dest.ip'     % dsp_name]
    udp_dest_port     = config['%s.udp.dest.port'   % dsp_name]
    udp_source_ip     = config['%s.udp.source.ip'   % dsp_name]
    udp_source_port   = config['%s.udp.source.port' % dsp_name]
    return (udp_dest_ip, udp_dest_port, udp_source_ip, udp_source_port)

def get_fw_config(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    try:
        adc_flip = config['%s.adc.flip' % dsp_name]
    except:
        adc_flip = 0

    try:
        dac_flip = config['%s.dac.flip' % dsp_name]
    except:
        dac_flip = 0

    return (adc_flip, dac_flip)   

def default_calib_filename(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    return config['%s.calib' % dsp_name]


def default_phasematrix(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    return config['%s.phasematrix' % dsp_name]


def take_data(dsp_name, npack, fr, fs=8e6, fsuffix=None, log=False, twos=True):
    '''Acquire data from a ROACH2 dsp system.
    
    Arguments:
    dsp_name  -- identify for the ROACH2, from /etc/dsprc
    npack     -- number of packets of data to acquire
    fr        -- current flux ramp rate
    fs        -- current sampling rate
    fuffix    -- optional suffix to add to filename
    log       -- if True, performs logging. Defaults to False
    twos      -- if True, R2Data will treat the fields as being two's
                 complement, but with fewer bits than the field width. E.g.,
                 in ADC mode, you want this to be set to True, because ADC mode
                 data returns 13-bit twos complement numbers in 16-bit fields.
                 But when you are receiving flux-ramp demodulated data (mode 0),
                 you want this to be False, because the 16 bit field contains a
                 16-bit two's complement number. For precise behavior, see the
                 R2Data constructor.

    Returns:
      If fsuffix is supplied, save data to a file and returns the filename.
      If fsuffix is not supplied, creates an R2Data object containing the data, and returns that.
    '''
    (dest_ip_str, dest_port, _, _) = get_udp_config(dsp_name)
    if fsuffix == None:
        if log:
            print(["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--stdout"])
        p = subprocess.Popen(["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--stdout"], stdout=subprocess.PIPE)
        data = p.stdout.read()
        rd = r2.R2Data(content=data, fs=fs, fr=fr, log=log, twos=twos)
        return rd
    else:
        if log:
            print(["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--file", fsuffix])
        p = subprocess.Popen(["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--file", fsuffix], stdout=subprocess.PIPE)
        fname = p.stdout.read()
        return fname.strip()
    

class R2_32Channel(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self.box = roach2_32chan.Roach2NIST(self.fpga)
        #self.ifBoard = if_board.IF_Board(self.fpga)
        #self._const_sampleRate = 249.65  # Msps
        self._const_sampleRate = 256.0  # Msps
        self._const_dac_dds_bitwidth = 24

    def read_number_of_channels(self):
        return 32

    def read_channel(self, channel):
        # register names
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        str_reg_pinc0 = 'DDC_chan' + str(channel) + '_pinc_dac'
        str_reg_pinc1 = 'DDC_chan' + str(channel) + '_dds_ddc_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'

        # Amplitude
        amp = self.fpga.read_int(str_reg_k) / float(2**15 -1)
        IQ_ratio = 1.0
        # frequencies
        freq_conv = self._const_sampleRate / 2.0**self._const_dac_dds_bitwidth
        freq_up   = self.fpga.read_int(str_reg_pinc0) * freq_conv 
        freq_down = self.fpga.read_int(str_reg_pinc1) * freq_conv
        print(str_reg_pinc0, self.fpga.read_int(str_reg_pinc0), self._const_sampleRate, self._const_dac_dds_bitwidth, freq_conv)

        # phase angles
        phase_conv = 360.0 / 2.0**self._const_dac_dds_bitwidth
        up_phase_I   = self.fpga.read_int(str_reg_dac_I) * phase_conv
        up_phase_Q   = self.fpga.read_int(str_reg_dac_Q) * phase_conv
        down_phase_I = self.fpga.read_int(str_reg_ddc_I) * phase_conv
        down_phase_Q = self.fpga.read_int(str_reg_ddc_Q) * phase_conv

        return (freq_up, freq_down, amp, IQ_ratio,
                up_phase_Q - up_phase_I, up_phase_I,
                down_phase_Q - down_phase_I, down_phase_I)

    def get_base_fres(self):
        return 256e6/2**24
    
    def write_channel(self, ch_num, fres_mult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        # note that we ignore IQ_rat, because 32-channel firmware does not support it

        print('write_channel.32', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, fres_mult)
        freq_Mhz = -freq # sign here is due to the way DDSs are defined in firmware
        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta
        #print('post', dac_theta_I, dac_theta_Q)
        #print('xxx', self.fpga.read_int('DDC_chan0_pof_dac_I'), self.fpga.read_int('DDC_chan0_pof_dac_Q'))
        self.box.prog_chan_ddc(fres_mult, freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, ch_num)
        #print('xxx', self.fpga.read_int('DDC_chan0_pof_dac_I'), self.fpga.read_int('DDC_chan0_pof_dac_Q'))
        self.box.prog_chan_power(amp, ch_num)
        #print('xxx', self.fpga.read_int('DDC_chan0_pof_dac_I'), self.fpga.read_int('DDC_chan0_pof_dac_Q'))

    def reset_tones(self):
        self.box.prog_dds()

    def read_demodulation(self):
        blanking_start = self.fpga.read_int('acc_blanking_start') / 64
        blanking_stop = self.fpga.read_int('acc_blanking_stop') / 64
        bitwidth = 32
        samplefreq = 256e6
        pinc = self.fpga.read_int('fr_mix_pinc0')
        freq = pinc *samplefreq / 2**bitwidth

        return (blanking_start, blanking_stop, freq)
   
    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency):
        self.fpga.write_int('acc_blanking_start', 64*blanking_start)
        self.fpga.write_int('acc_blanking_stop', 64*blanking_stop)
        self.box.progFRMix(mix_frequency)
   
    def get_data_modes(self):
        return [
            (0, 'Mode 0 - 4 Tone Flux Ramp Demod Output'),
            (1, 'Mode 1 - 4 Tone Accumulator Output'),
            (2, 'Mode 2 - 4 Tone FR LO mix'),
            (3, 'Mode 3 - 4 Tone data R and I after arctan1'),
            (4, 'Mode 4 - 4 Tone data R and I after DDC'),
            (5, 'Mode 5 - raw ADC I and Q data'),]

    def read_data_mode(self):
        return self.fpga.read_int('data_selector')

    def write_data_mode(self, mode):
        self.box.prog_data_packetizer(mode)

    def read_centering(self):
        return self.fpga.read_int('center_translate_enable') and self.fpga.read_int('center_rotate_enable')

    def write_centering(self, val):
        self.fpga.write_int('center_translate_enable', val)
        self.fpga.write_int('center_rotate_enable', val)

    def read_flux_ramp_freq(self):
        return self.fpga.read_int('info_fluxramp_rate')

    def write_flux_ramp_freq(self, val):
        return self.fpga.write_int('info_fluxramp_rate', val)

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        return self.fpga.listdev()

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        self.fpga.write_int(name, value)

    def take_data(self, npack, fr, fs=4e6, twos=True):
        return take_data(self.dsp_name, npack, fr, fs=fs, twos=twos)

    def power_up(self, firmware):
        # commenting out IF board stuff because we no longer use the IF board.
        # We can remote the code entirely once HOLMES also stops using the IF
        # board.

        #self.fpga.progdev('if_board.bof')
        #self.ifBoard.progAdcClock2(512e6)
        #self.ifBoard.muxes(1, 0, 0, 0, 1)
        
        self.fpga.progdev(firmware)
        #self.ifBoard.progAdcClock2(512e6)
        #self.ifBoard.muxes(1,0,0,0,1)

        '''Get the Tengbe ready'''
        (dest_ip_str, dest_port, source_ip_str, source_port) = get_udp_config(self.dsp_name)
        dest_ip = struct.unpack("!L", socket.inet_aton(dest_ip_str))[0]
        source_ip = struct.unpack("!L", socket.inet_aton(source_ip_str))[0]
        mac_base = (2 << 40) + (2 << 32)
        self.fpga.tap_start('tap3', 'tengbe_gbe0', mac_base + source_ip, source_ip, source_port)
        self.write_int('tengbe_dest_ip', dest_ip)
        self.write_int('tengbe_dest_port', dest_port)
        time.sleep(7)  # sleep for a bit so it can build the routing table

        self.box.prog_data_packetizer(4)

        #self.fpga.write_int('acc_channel_count', 4) # xxx needed anymore?
        self.fpga.write_int('acc_blanking_start', 158)
        self.fpga.write_int('acc_blanking_stop', 54)
        self.box.progFRMix(153728.49)

        # reset DAC - seems to often be required
        self.fpga.write_int('reset', 8)
        time.sleep(1)
        self.fpga.write_int('reset', 0)
        print('Initialization Complete')

    def prog_chan_center(self, channel, x0, y0):
        self.box.prog_chan_center(x0, y0, channel)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)


class R2_16Channel(R2_32Channel):
    def __init__(self, dsp_name):
        super(R2_16Channel, self).__init__(dsp_name)
        self.box.channel_count = 16

    def read_number_of_channels(self):
        return 16

    def read_number_of_channels_streamed(self):
        return self.read_number_of_channels()

    def read_max_streamed_channel(self):
        return self.read_number_of_channels()

    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency):
        self.fpga.write_int('acc_blanking_start', 32*blanking_start)
        self.fpga.write_int('acc_blanking_stop', 32*blanking_stop)
        self.box.progFRMix(mix_frequency)


#++++++++++++++++++++++++++++++
class R2_16Channel_Full(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self._const_sampleRate = 256.0  # Msps
        self._const_dac_dds_bitwidth = 24

    def read_number_of_channels(self):
        return 16

    def read_number_of_channels_streamed(self):
        return self.read_number_of_channels()

    def read_max_streamed_channel(self):
        return self.read_number_of_channels()

    def read_channel(self, channel):
        # register names
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        str_reg_pinc1 = 'DDC_chan' + str(channel) + '_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'

        # Amplitude
        #amp = (self.fpga.read_int(str_reg_k) & 0xffff) 
        amp_I = (self.fpga.read_int(str_reg_k) & 0xFFFF0000) >> 16
        amp_Q = self.fpga.read_int(str_reg_k) & 0x0000FFFF
        if(amp_I > 0 and amp_Q > 0):
            IQ_Ratio = float(amp_I)/float(amp_Q)
        else:
            # If either or or both are zero
            IQ_Ratio = 1.0
        print('read_Channel:IQ_Ratio amp_I=' + str(amp_I) + ' amp_Q=' + str(amp_Q) + ' I/Q=' + str(IQ_Ratio))
        amp = float(amp_I) / (2.0**15 - 1.0)
        # frequencies
        freq_conv = self._const_sampleRate / 2.0**self._const_dac_dds_bitwidth
        freq_down = self.fpga.read_int(str_reg_pinc1) * freq_conv
        freq_up = freq_down

        # phase angles
        phase_conv = 360.0 / 2.0**self._const_dac_dds_bitwidth
        up_phase_I   = self.fpga.read_int(str_reg_dac_I) * phase_conv
        up_phase_Q   = self.fpga.read_int(str_reg_dac_Q) * phase_conv
        down_phase_I = self.fpga.read_int(str_reg_ddc_I) * phase_conv
        down_phase_Q = self.fpga.read_int(str_reg_ddc_Q) * phase_conv

        #range checks for phases beyond 360 degrees
        if(up_phase_I >= 360.0):
            up_phase_I -= 360.0
        elif(up_phase_I <= -360.0):
            up_phase_I += 360.0
        else:
            None
        
        if(up_phase_Q >= 360.0):
            up_phase_Q -= 360.0
        elif(up_phase_Q <= -360.0):
            up_phase_Q += 360.0
        else:
            None
        
        if(down_phase_I >= 360.0):
            down_phase_I -= 360.0
        elif(down_phase_I <= -360.0):
            down_phase_I += 360.0
        else:
            None
        
        if(down_phase_Q >= 360.0):
            up_phase_Q -= 360.0
        elif(up_phase_Q <= -360.0):
            up_phase_Q += 360.0
        else:
            None
        
        return (freq_up, freq_down, amp, IQ_Ratio,
                up_phase_Q - up_phase_I, up_phase_I,
                down_phase_Q - down_phase_I, down_phase_I)

    def get_base_fres(self):
        return 256.0e6/2.0**24
    
    def write_channel(self, ch_num, fres_mult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        freq_Mhz = -1*freq
        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta

        channel = ch_num

        # if(freq_Mhz > 256.0):  # DDS nyquist frequency
        #     return -1
        # #if(freq_Mhz < 0):
        # #    return 1
        # if(dac_theta_I > 360):
        #     return -1
        # if(dac_theta_Q > 360):
        #     return -1
        # if(ddc_theta_I > 360):
        #     return -1
        # if(ddc_theta_Q > 360):
        #     return -1
        # if(dac_theta_I < -360):
        #     return -1
        # if(dac_theta_Q < -360):
        #     return -1
        # if(ddc_theta_I < -360):
        #     return -1
        # if(ddc_theta_Q < -360):
        #     return -1
        # TODO: fix channel number check

        if(channel > (16 - 1)):  # zero indexed channel count
            return -1
        
        # The largest amplitude is always equal to the amp parameter. The ratio
        # of I to Q is equal to IQ_rat
        if IQ_rat > 1.0:
            amp_I = amp
            amp_Q = amp / IQ_rat
        else:
            amp_I = amp * IQ_rat
            amp_Q = amp

        f_res = self._const_sampleRate*1.0e6/2**self._const_dac_dds_bitwidth*fres_mult
        f_dac = f_res*np.around(freq_Mhz*1.0e6/f_res)

        pinc = int(f_dac / (self._const_sampleRate*1.0e6) * 2.0**self._const_dac_dds_bitwidth)
        poff_dac_I = int(dac_theta_I * 2**self._const_dac_dds_bitwidth / 360.0)
        poff_dac_Q = int(dac_theta_Q * 2**self._const_dac_dds_bitwidth / 360.0)
        poff_ddc_I = int(ddc_theta_I * 2**self._const_dac_dds_bitwidth / 360.0)
        poff_ddc_Q = int(ddc_theta_Q * 2**self._const_dac_dds_bitwidth / 360.0)

        str_reg_pinc0 = 'DDC_chan' + str(channel) + '_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'
        str_reg_valid0 = 'DDC_ddc_valid'
        str_reg_valid1 = 'DDC_dac_dds_valid'
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        
        # Pack the amp_i and amp_q for the register
        amp_I_int = int(((2 ** 15) - 1) * amp_I)
        amp_Q_int = int(((2 ** 15) - 1) * amp_Q)
        k = amp_I_int << 16 | amp_Q_int

        self.write_int(str_reg_pinc0, pinc)
        self.write_int(str_reg_dac_I, poff_dac_I)
        self.write_int(str_reg_dac_Q, poff_dac_Q)
        self.write_int(str_reg_ddc_I, poff_ddc_I)
        self.write_int(str_reg_ddc_Q, poff_ddc_Q)
        self.write_int(str_reg_valid0, 0)
        self.write_int(str_reg_valid0, 1)
        self.write_int(str_reg_valid0, 0)
        self.write_int(str_reg_valid1, 0)
        self.write_int(str_reg_valid1, 1)
        self.write_int(str_reg_valid1, 0)
        self.write_int(str_reg_k, k)

        print('write_channel.16.full', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, fres_mult)

        return 0 

    def reset_tones(self):
        self.write_int('DDC_dac_dds_valid', 0)
        self.write_int('DDC_dac_dds_valid', 1)
        self.write_int('DDC_dac_dds_valid', 0)
   
    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency_hz):
        bitwidth = 32
        pinc = (mix_frequency_hz/1.0e6 * 2.0**bitwidth / self._const_sampleRate)
        self.write_int('acc_blanking_start', blanking_start)
        self.write_int('acc_blanking_stop', blanking_stop)
        self.write_int('fr_mix_pinc0', int(pinc))
        self.write_int('acc_acc_reset', 0)
        self.write_int('acc_acc_reset', 1)
        self.write_int('acc_acc_reset', 0)
   
    def get_data_modes(self):
        # TODO: Mode 2 just will not work, way to fast for 10GBe, Remove?
        return [
            (0, 'Mode 0 - 4 Tone Flux Ramp Demod Output'),
            (1, 'Mode 1 - Do Not Use Accumulator Output'),
            (2, 'Mode 2 - Do Not Use FR LO mix'),
            (3, 'Mode 3 - All Channel after arctan1'),
            (4, 'Mode 4 - Single Channel After DDC'),
            (5, 'Mode 5 - raw ADC I and Q data')]

    def read_data_mode_channel(self):
        return self.read_int('data_dm4_chan_select')
    
    def write_data_mode_channel(self, ch):
        return self.write_int('data_dm4_chan_select', ch)

    def write_data_mode(self, mode):
        # 0x0005 - 16-bit signed real
        # 0x0006 - 32-bit signed real
        # 0x0016 - 32-bit signed complex
        packetType = 0x00
        packetVersion = 0x00
        flags = 0x00
        numChannels = 0x01

        if (mode == 0): # FRDM, always all 128 channels
            numChannels = 16
            flags = 0x0005
            packetVersion = 0x01
        elif (mode == 1): # accumulator output, up to 128 channels
            flags = 0x0016
        elif (mode == 2): # post-pfb, up to 64 channels
            flags = 0x0016
        elif (mode == 3): # arctan1, up to 128 channels
            flags = 0x0005
        elif (mode == 4): # post bin-mix, post-fir, 1 channel only
            # xxx should we check or report value of register indicating which channel?
            numChannels = 1
            flags = 0x0016
        elif (mode == 5): # ADC co-added
            numChannels = 2
            flags = 0x0005
        
        word_len = 1 << (flags & 0x3)
        if (flags & 0b10000):
            bytes_per_sample = word_len * 2
        else:
            bytes_per_sample = word_len

        max_num_bytes = 8000
        sampPerChannel = int(max_num_bytes/bytes_per_sample/numChannels)
        frameSize = numChannels * sampPerChannel * bytes_per_sample / 8
        frameIncrement = sampPerChannel
        packetFrameSettings = frameIncrement << 16 | frameSize << 0

        #print(bytes_per_sample, frameSize, sampPerChannel)

        self.write_int('data_enable', 0)
        self.write_int('reset', 0x5)
        self.write_int('data_mode_selector', mode)
        self.write_int('data_packetType', packetType)
        self.write_int('data_packetVersion', packetVersion)
        self.write_int('data_channelCount', numChannels)
        self.write_int('data_channelSamp', sampPerChannel)
        self.write_int('data_flags', flags)
        self.write_int('data_packetFrameSettings', packetFrameSettings)
        
        if mode == 5:
            self.write_int('data_enable', 0)
            self.write_int('reset', 0x1)
            self.write_int('reset', 0x5)
            self.write_int('data_enable', 1)
            self.write_int('reset', 0x0)
        else:
            self.write_int('data_enable', 0)
            self.write_int('reset', 0x4)
            self.write_int('reset', 0x5)
            self.write_int('reset', 0x1)
            self.write_int('reset', 0x0)
            self.write_int('data_enable', 1)
    
    def list_registers(self):
        return self.fpga.listdev()

    def read_centering(self):
        return self.read_int('center_translate_enable') and self.read_int('center_rotate_enable')

    def write_centering(self, val):
        self.write_int('center_translate_enable', val)
        self.write_int('center_rotate_enable', val)

    def read_flux_ramp_freq(self):
        return self.read_int('info_fluxramp_rate')

    def write_flux_ramp_freq(self, val):
        return self.write_int('info_fluxramp_rate', int(val))

    def enable_roatation(self, enable):
        pass

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        self.fpga.write_int(name, value)

    def take_data(self, npack, fr, fs=4e6, twos=True):
        return take_data(self.dsp_name, npack, fr, fs=fs, twos=twos)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def prog_chan_center(self, channel, x_not, y_not):
        x0_fw = int(-x_not / 2.0**4)
        y0_fw = int(-y_not / 2.0**4)
        x0y0_packed = ((x0_fw & 0xFFFF) << 16) | (y0_fw & 0xFFFF)
        self.write_int('center_translate_din', x0y0_packed)
        self.write_int('center_translate_wr_addr', channel)
        self.write_int('center_translate_wr_en', 0)
        self.write_int('center_translate_wr_en', 1)
        self.write_int('center_translate_wr_en', 0)

        if (x_not == 0):
            x_rot = 0
        else:
            x_rot = int(-x_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        if (y_not == 0):
            y_rot = 0
        else:
            y_rot = int(y_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        xy_rot_packed = ((x_rot & 0xFFFF) << 16) | (y_rot & 0xFFFF)
        self.write_int('center_rotate_din', xy_rot_packed)
        self.write_int('center_rotate_wr_addr', channel)
        self.write_int('center_rotate_wr_en', 0)
        self.write_int('center_rotate_wr_en', 1)
        self.write_int('center_rotate_wr_en', 0)

    def read_demodulation(self):
        blanking_start = self.read_int('acc_blanking_start')
        blanking_stop = self.read_int('acc_blanking_stop')
        bitwidth = 32
        samplefreq = 256e6
        pinc = self.read_int('fr_mix_pinc0')
        freq = pinc *samplefreq / 2**bitwidth
        return (blanking_start, blanking_stop, freq)

    def read_data_mode(self):
        return self.read_int('data_mode_selector')

    def power_up(self, firmware):
        self.fpga.progdev(firmware)

        #Get the Tengbe ready'''
        (dest_ip_str, dest_port, source_ip_str, source_port) = get_udp_config(self.dsp_name)
        dest_ip = struct.unpack("!L", socket.inet_aton(dest_ip_str))[0]
        source_ip = struct.unpack("!L", socket.inet_aton(source_ip_str))[0]
        mac_base = (2 << 40) + (2 << 32)
        self.fpga.tap_start('tap3', 'tengbe_gbe0', mac_base + source_ip, source_ip, source_port)
        self.write_int('tengbe_dest_ip', dest_ip)
        self.write_int('tengbe_dest_port', dest_port)
        time.sleep(4)  # sleep for a bit so it can build the routing table

        self.write_data_mode_channel(0)
        self.write_data_mode(4)

        self.write_demodulation(128, 64, 125.0e3)

        # reset DAC - seems to often be required
        self.write_int('reset', 8)
        time.sleep(0.5)
        self.write_int('reset', 0)
        print('Initialization Complete')

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)


#=====================
class R2_32Channel_Full(R2_16Channel_Full):
    def __init__(self, dsp_name):
        super(R2_32Channel_Full, self).__init__(dsp_name)
        self.const_num_channels = 32

    def read_number_of_channels(self):
        return self.const_num_channels

    def write_channel(self, ch_num, fres_mult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        #TODO: Add Support for IQ_Rar for full bandwidth FW
        print('write_channel.32.full', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, fres_mult)

        freq_Mhz = -1*freq
        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        # ddc_theta_I = down_phase_offset - 180.0
        ddc_theta_Q = down_phase_offset + down_iq_delta

        channel = ch_num

        # if(freq_Mhz > 256.0):  # DDS nyquist frequency
        #     return -1
        #if(freq_Mhz < 0):
        #    return 1
        # if(dac_theta_I > 360):
        #     return -1
        # if(dac_theta_Q > 360):
        #     return -1
        # if(ddc_theta_I > 360):
        #     return -1
        # if(ddc_theta_Q > 360):
        #     return -1
        # if(dac_theta_I < -360):
        #     return -1
        # if(dac_theta_Q < -360):
        #     return -1
        # if(ddc_theta_I < -360):
        #     return -1
        # if(ddc_theta_Q < -360):
        #     return -1
        if(channel > (32 - 1)):  # zero indexed channel count
            return -1
        
        f_res = self._const_sampleRate*1.0e6/2**self._const_dac_dds_bitwidth*fres_mult
        f_dac = f_res*np.around(freq_Mhz*1.0e6/f_res)

        pinc = int(f_dac / (self._const_sampleRate*1.0e6) * 2.0**self._const_dac_dds_bitwidth)
        poff_dac_I = int(dac_theta_I * 2**self._const_dac_dds_bitwidth / 360.0)
        poff_dac_Q = int(dac_theta_Q * 2**self._const_dac_dds_bitwidth / 360.0)
        poff_ddc_I = int(ddc_theta_I * 2**self._const_dac_dds_bitwidth / 360.0)
        poff_ddc_Q = int(ddc_theta_Q * 2**self._const_dac_dds_bitwidth / 360.0)

        str_reg_pinc0 = 'DDC_chan' + str(channel) + '_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'
        str_reg_valid0 = 'DDC_ddc_valid'
        str_reg_valid1 = 'DDC_dac_dds_valid'
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        
        if IQ_rat > 1.0:
            amp_I = amp
            amp_Q = amp / IQ_rat
        else:
            amp_I = amp * IQ_rat
            amp_Q = amp
        amp_I_int = int(((2 ** 15) - 1) * amp_I)
        amp_Q_int = int(((2 ** 15) - 1) * amp_Q)
        k = amp_I_int << 16 | amp_Q_int
        
        self.write_int(str_reg_pinc0, pinc)
        self.write_int(str_reg_dac_I, poff_dac_I)
        self.write_int(str_reg_dac_Q, poff_dac_Q)
        self.write_int(str_reg_ddc_I, poff_ddc_I)
        self.write_int(str_reg_ddc_Q, poff_ddc_Q)
        self.write_int(str_reg_valid0, 0)
        self.write_int(str_reg_valid0, 1)
        self.write_int(str_reg_valid0, 0)
        self.write_int(str_reg_valid1, 0)
        self.write_int(str_reg_valid1, 1)
        self.write_int(str_reg_valid1, 0)
        self.write_int(str_reg_k, k)
        return 0

    def prog_chan_center(self, channel, x_not, y_not):
        x0_fw = int(-x_not / 2.0**4)
        y0_fw = int(-y_not / 2.0**4)
        x0y0_packed = ((x0_fw & 0xFFFF) << 16) | (y0_fw & 0xFFFF)

        if (x_not == 0):
            x_rot = 0
        else:
            x_rot = int(-x_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        if (y_not == 0):
            y_rot = 0
        else:
            y_rot = int(y_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        xy_rot_packed = ((x_rot & 0xFFFF) << 16) | (y_rot & 0xFFFF)

        #Channels 16 to 31 have a different centering block name
        if (channel >= self.const_num_channels/2):
            self.write_int('center_translate1_din', x0y0_packed)
            self.write_int('center_translate1_wr_addr', channel-16)
            self.write_int('center_translate1_wr_en', 0)
            self.write_int('center_translate1_wr_en', 1)
            self.write_int('center_translate1_wr_en', 0)  
            self.write_int('center_rotate1_din', xy_rot_packed)
            self.write_int('center_rotate1_wr_addr', channel-16)
            self.write_int('center_rotate1_wr_en', 0)
            self.write_int('center_rotate1_wr_en', 1)
            self.write_int('center_rotate1_wr_en', 0)
        else:
            self.write_int('center_translate_din', x0y0_packed)
            self.write_int('center_translate_wr_addr', channel)
            self.write_int('center_translate_wr_en', 0)
            self.write_int('center_translate_wr_en', 1)
            self.write_int('center_translate_wr_en', 0)  
            self.write_int('center_rotate_din', xy_rot_packed)
            self.write_int('center_rotate_wr_addr', channel)
            self.write_int('center_rotate_wr_en', 0)
            self.write_int('center_rotate_wr_en', 1)
            self.write_int('center_rotate_wr_en', 0)

    def get_data_modes(self):
        # TODO: Mode 1, 2, 3 Either wont work or not what expected, remove?
        return [
            (0, 'Mode 0 - 4 Tone Flux Ramp Demod Output'),
            (1, 'Mode 1 - Do Not Use Accumulator Output'),
            (2, 'Mode 2 - Do Not Use FR LO mix'),
            (3, 'Mode 3 - Do Not Use arctan0'),
            (4, 'Mode 4 - Single Channel After DDC'),
            (5, 'Mode 5 - raw ADC I and Q data')]
            
    def write_data_mode(self, mode):
        # 0x0005 - 16-bit signed real
        # 0x0006 - 32-bit signed real
        # 0x0016 - 32-bit signed complex
        packetType = 0x00
        packetVersion = 0x00
        flags = 0x00
        numChannels = 0x01

        if (mode == 0): # FRDM, always all 128 channels
            numChannels = 32
            flags = 0x0005
            packetVersion = 0x01
        elif (mode == 1): # accumulator output, up to 128 channels
            flags = 0x0016
        elif (mode == 2): # post-pfb, up to 64 channels
            flags = 0x0016
        elif (mode == 3): # arctan1, up to 128 channels
            flags = 0x0005
        elif (mode == 4): # post bin-mix, post-fir, 1 channel only
            # xxx should we check or report value of register indicating which channel?
            numChannels = 1
            flags = 0x0016
        elif (mode == 5): # ADC co-added
            numChannels = 2
            flags = 0x0005
        
        word_len = 1 << (flags & 0x3)
        if (flags & 0b10000):
            bytes_per_sample = word_len * 2
        else:
            bytes_per_sample = word_len

        max_num_bytes = 8000
        sampPerChannel = int(max_num_bytes/bytes_per_sample/numChannels)
        frameSize = numChannels * sampPerChannel * bytes_per_sample / 8
        frameIncrement = sampPerChannel
        packetFrameSettings = frameIncrement << 16 | frameSize << 0

        #print(bytes_per_sample, frameSize, sampPerChannel)

        self.write_int('data_enable', 0)
        self.write_int('reset', 0x5)
        self.write_int('data_mode_selector', mode)
        self.write_int('data_packetType', packetType)
        self.write_int('data_packetVersion', packetVersion)
        self.write_int('data_channelCount', numChannels)
        self.write_int('data_channelSamp', sampPerChannel)
        self.write_int('data_flags', flags)
        self.write_int('data_packetFrameSettings', packetFrameSettings)
        
        if mode == 5:
            self.write_int('data_enable', 0)
            self.write_int('reset', 0x1)
            self.write_int('reset', 0x5)
            self.write_int('data_enable', 1)
            self.write_int('reset', 0x0)
        else:
            self.write_int('data_enable', 0)
            self.write_int('reset', 0x4)
            self.write_int('reset', 0x5)
            self.write_int('reset', 0x1)
            self.write_int('reset', 0x0)
            self.write_int('data_enable', 1)


class R2_ACBias(R2_32Channel):
    def __init__(self, dsp_name):
        super(R2_ACBias, self).__init__(dsp_name)
        self.box = roach2_1chan.Roach2NIST(self.fpga)

    def read_number_of_channels(self):
        return 1

    def read_number_of_channels_streamed(self):
        return self.read_number_of_channels()

    def read_max_streamed_channel(self):
        return self.read_number_of_channels()

    def power_up(self, firmware):
        self.fpga.progdev(firmware)

        #Reset the DACs for proper operation
        self.write_int('reset_dac', 8)
        time.sleep(0.5)
        self.write_int('reset_dac', 0)

        #Get the Tengbe ready
        (dest_ip_str, dest_port, source_ip_str, source_port) = get_udp_config(self.dsp_name)
        dest_ip = struct.unpack("!L", socket.inet_aton(dest_ip_str))[0]
        source_ip = struct.unpack("!L", socket.inet_aton(source_ip_str))[0]
        mac_base = (2 << 40) + (2 << 32)
        self.fpga.tap_start('tap3', 'tengbe_gbe0', mac_base + source_ip, source_ip, source_port)
        self.write_int('tengbe_dest_ip', dest_ip)
        self.write_int('tengbe_dest_port', dest_port)
        time.sleep(7)  # sleep for a bit so it can build the routing table

        self.box.prog_data_packetizer(4)

        self.fpga.write_int('acc_blanking_start', 158)
        self.fpga.write_int('acc_blanking_stop', 54)
        self.box.progFRMix(153728.49)
        print('Initialization Complete')


class R2_128Channel(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self.qdr0 = qdr.Qdr(self.fpga, 'qdr0', 256e6)
        self.qdr1 = qdr.Qdr(self.fpga, 'qdr1', 256e6)
        self._const_sampleRate = 256.0  # Msps
        self._const_dac_dds_bitwidth = 24

    def read_number_of_channels(self):
        return 128

    def read_channel(self, channel):
         # xxx actually no longer a valid method to call
        return (0.0, 0.0, 0.0,
                0.0, 0.0, 0.0,
                0.0, 0.0)

    def write_channel(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        '''This always writes the DAC/DDC DDSs'''
        #print('write_channel.128 parms', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset)

        (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq)
        #print('tone', ch_num, f_dac, f_ddc_mix, amp)

        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta

        #self.box.prog_chan_ddc(freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, ch_num)
        #self.box.prog_chan_power(amp, ch_num)

        # Note that we multiply the frequencies by -1 here. This is due to the way that
        # the dds is defined in firmware.
        #
        # The "step_phase" variable determines the phase difference between the
        # two DDSs that drive the DAC. These DDSs are generated at 256 MHz, but
        # sent in alternating 512 MHz clock cycles. This allows us to generate
        # tones with the DDSs up to 256 MHz. But you must apply a
        # frequency-dependent phase offset between them.
        pinc_dac = int(-f_dac/1e6 * 2**self._const_dac_dds_bitwidth / self._const_sampleRate)
        pinc_ddc = int(-f_ddc_mix/1e6 * 2**self._const_dac_dds_bitwidth / self._const_sampleRate)

        step_phase = 180.0*(-f_dac/1e6)/self._const_sampleRate 
        poff_dac_I0 = int(dac_theta_I * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_I1 = int((dac_theta_I + step_phase) * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q0 = int(dac_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q1 = int((dac_theta_Q + step_phase) * 2**self._const_dac_dds_bitwidth / 360)

        poff_ddc_Q = int(ddc_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_ddc_I = int(ddc_theta_I * 2**self._const_dac_dds_bitwidth / 360)

        # The largest amplitude is always equal to the amp parameter. The ratio
        # of I to Q is equal to IQ_rat
        k = int(((2 ** 15) - 1) * amp)
        if IQ_rat > 1.0:
            k_I = k
            k_Q = k/IQ_rat
        else:
            k_I = k*IQ_rat
            k_Q = k

        self.write_int('dac_dds_kI', k_I)
        self.write_int('dac_dds_kQ', k_Q)
        self.write_int('dac_dds_pinc', pinc_dac)
        self.write_int('dac_dds_pof_I0', poff_dac_I0)
        self.write_int('dac_dds_pof_I1', poff_dac_I1)
        self.write_int('dac_dds_pof_Q0', poff_dac_Q0)
        self.write_int('dac_dds_pof_Q1', poff_dac_Q1)
        self.write_int('dac_dds_valid', 0)
        self.write_int('dac_dds_valid', 1)
        self.write_int('dac_dds_valid', 0)

        self.write_int('bin_mix_dds_pinc', pinc_ddc)
        self.write_int('bin_mix_dds_pof_I', poff_ddc_I)
        self.write_int('bin_mix_dds_pof_Q', poff_ddc_Q)
        self.write_int('bin_mix_dds_valid', 0)
        self.write_int('bin_mix_dds_valid', 1)
        self.write_int('bin_mix_dds_valid', 0)

        self.write_bram([ch_num], fmult, [freq])

        return f_dac

    def get_base_fres(self):
        return 2e6/(8192)
    
    def calculate_freqs(self, fmult, freq):
        f_desired = freq*1e6
        f_res = self.get_base_fres()*fmult
        f_dac = f_res*np.around(f_desired/f_res)
        pfb_bin = int(np.around(f_dac/1e6))
        f_ddc_mix = -(f_dac - pfb_bin*1e6)
        return (f_dac, f_ddc_mix, pfb_bin)

    def generate_IQ(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, round_method='around'):
        '''private helper'''
        t_qdr = np.linspace(0, 2**21-1, 2**21)
        t_mix = np.linspace(0, 2**21/128-1, 2**21/128)
        I_dac = np.zeros_like(t_qdr)
        Q_dac = np.zeros_like(t_qdr)
        I_mix = np.zeros(2**21)
        Q_mix = np.zeros_like(I_mix)
        for k in xrange(len(ch_num)):
            (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq[k])

            print('tone', k, ch_num[k], f_dac, f_ddc_mix, amp[k], up_phase_offset[k], up_iq_delta[k], down_phase_offset[k], down_iq_delta[k])
            
            # Following lines are useful for testing
            #(f_mod, _, _) = self.calculate_freqs(1.0, 0.010*(k+1))
            #IQ_dac = amp[k] * np.exp(1j * (2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k])/180 * np.pi)) * np.exp(1j * 2 * np.pi * f_mod * t_qdr/512e6)
            #I_dac += np.real(IQ_dac)
            #Q_dac += np.imag(IQ_dac)

            # The largest amplitude is always equal to the amp parameter. The ratio
            # of I to Q is equal to IQ_rat
            if IQ_rat[k] > 1.0:
                amp_I = amp[k]
                amp_Q = amp[k]/IQ_rat[k]
            else:
                amp_I = amp[k]*IQ_rat[k]
                amp_Q = amp[k]

            I_dac += amp_I * np.cos(2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k])/180 * np.pi)
            Q_dac += amp_Q * np.sin(2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k] + up_iq_delta[k])/180 * np.pi)
            
            for i in xrange(2**21/128):
                I_mix[i*128+ch_num[k]] = np.cos(2 * np.pi * f_ddc_mix * t_mix[i]/2e6 + (down_phase_offset[k])/180 * np.pi)
                Q_mix[i*128+ch_num[k]] = np.sin(2 * np.pi * f_ddc_mix * t_mix[i]/2e6 + (down_phase_offset[k] + down_iq_delta[k])/180 * np.pi)
            
        def round(v, lim):
            v *= lim
            v[v >  lim] =  lim
            v[v < -lim] = -lim
            if round_method == 'around':
                return np.around(v).astype('int16')
            else:
                return v.astype('int16')
        I_clipped = len(I_dac[I_dac > 1.0]) + len(I_dac[I_dac < -1.0])
        Q_clipped = len(Q_dac[Q_dac > 1.0]) + len(Q_dac[Q_dac < -1.0])
        print('num clipped I %d (%f %%) ' % (I_clipped, 100.0 * I_clipped/len(I_dac)))
        print('num clipped Q %d (%f %%) ' % (Q_clipped, 100.0 * Q_clipped/len(Q_dac)))
        
        I_dac = round(I_dac, 2**15-2)
        Q_dac = round(Q_dac, 2**15-2)

        # We use 2**14 here instead of 2**15 to keep the overall size of the
        # resonance arc within the bit depth of the the bin mix. John Gard
        # can explain this better.
        I_mix = round(I_mix, 2**14-2)
        Q_mix = round(Q_mix, 2**14-2)

        return (I_dac, Q_dac, I_mix, Q_mix)

    def write_all_channels(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        
        #
        # Setup QDR for DAC and DDC mix
        #
        (I_dac, Q_dac, I_mix, Q_mix) = self.generate_IQ(ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset)
        
        lut_packed = ''
        for i in range(len(I_dac)/2):
            I_temp0 = struct.pack('>h', I_dac[2 * i])
            Q_temp0 = struct.pack('>h', Q_dac[2 * i])
            I_temp1 = struct.pack('>h', I_dac[2 * i + 1])
            Q_temp1 = struct.pack('>h', Q_dac[2 * i + 1])
            # The firmware reads from the QDR in 8-bytes chunks.
            # Order of data within chunks is, from lsb to msb,
            # I0, I1, Q0, Q1.
            lut_packed += Q_temp1 + Q_temp0 + I_temp1 + I_temp0

        print('begin QDR0 write')
        self.write_int('dac_select_qdr_ndds', 1)  #Select the QDR as the DAC driver
        self.write_int('dac_qdr_enable', 0)  #Stop Reading to the QDR from the Firmware side
        self.fpga.write('qdr0_memory', lut_packed[:2**22], 0)
        self.fpga.write('qdr0_memory', lut_packed[2**22:], 2**22)
        self.write_int('dac_qdr_enable', 1)
        print('end QDR0 write')


        lut_out0 = self.fpga.read('qdr0_memory', 2**22, 0)
        lut_out1 = self.fpga.read('qdr0_memory', 2**22, 2**22)

        print(lut_out0 == lut_packed[:2**22], lut_out1 == lut_packed[2**22:])

        lut_packed = ''
        for i in range(len(I_mix)/2):
            I_temp0 = struct.pack('>h', 0)
            Q_temp0 = struct.pack('>h', 0)
            I_temp1 = struct.pack('>h', I_mix[i])
            Q_temp1 = struct.pack('>h', Q_mix[i])
            # The firmware reads from the QDR in 8-bytes chunks.
            # Order of data within chunks is, from lsb to msb,
            # 0, 0, I, Q.
            lut_packed += Q_temp1 + I_temp1 + Q_temp0 + I_temp0

        print('begin QDR1 write')
        self.write_int('bin_mix_qdr_rd_en', 0)
        self.fpga.write('qdr1_memory', lut_packed[:2**22], 0)
        self.fpga.write('qdr1_memory', lut_packed[2**22:], 2**22)
        self.write_int('bin_mix_qdr_rd_en', 1)
        
        self.write_int('free_run_sync', 0)
        self.write_int('free_run_sync', 1)
        self.write_int('free_run_sync', 0)
        
        self.write_int('bin_mix_enable', 1)
        self.write_int('fine_fir_enable', 1)
        self.write_int('bin_mix_select_qdr_ndds', 1)
        print('end QDR1 write')

        self.write_bram(ch_num, fmult, freq)

    def write_bram(self, ch_num, fmult, freq):
        #
        # Setup BRAM that maps channels to PFB bins
        #

        # First write all zeroes to the BRAM to ensure that it is truly zero
        # (It retains between firmware programming but not power cycles)
        self.write_int('bin_buffer_din', 0x0000)
        self.write_int('bin_buffer_wr_en', 0)
        for addr in range(128):
            self.write_int('bin_buffer_wr_en', 0)
            self.write_int('bin_buffer_addr', addr)
            self.write_int('bin_buffer_wr_en', 1)

        # Now write now BRAM value
        for k in xrange(len(freq)):
            (_, _, pfb_bin) = self.calculate_freqs(fmult, freq[k])
            bin_buffer_din = (pfb_bin & 0x1FF) | 1 << 9
            self.write_int('bin_buffer_din', bin_buffer_din)
            self.write_int('bin_buffer_addr', ch_num[k])
            self.write_int('bin_buffer_wr_en', 0)
            self.write_int('bin_buffer_wr_en', 1)
            self.write_int('bin_buffer_wr_en', 0)
            
        # set tengbe stuff for new channel settings. The only thing this will
        # actually change are the channel counts and packet size
        self.write_data_mode(self.read_data_mode())
        
    def reset_tones(self):
        # xxx commented out for now
        pass
        #self.box.prog_dds()

    def read_demodulation(self):
        blanking_start = self.read_int('acc_blanking_start')
        blanking_stop = self.read_int('acc_blanking_stop')
        pinc = self.read_int('fr_mix_pinc')

        bitwidth = 32
        freq = pinc * self._const_sampleRate * 1e6 / 2**bitwidth

        return (blanking_start, blanking_stop, freq)
   
    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency):
        bitwidth = 32
        pinc = (mix_frequency/1e6 * 2**bitwidth / self._const_sampleRate)

        self.write_int('acc_blanking_start', blanking_start)
        self.write_int('acc_blanking_stop', blanking_stop)
        self.write_int('fr_mix_pinc', int(pinc))
        self.write_int('acc_reset', 0)
        self.write_int('acc_reset', 1)
        self.write_int('acc_reset', 0)

    def get_data_modes(self):
        return [
            (0, 'Mode 0 - 128 Channel Flux Ramp Demod Output'),
            (1, 'Mode 1 - 1-128 Channel Accumulator Output'),
            (2, 'Mode 2 - 1-64 Channel after PFB'),
            (3, 'Mode 3 - 1-128 Channel data after arctan1'),
            (4, 'Mode 4 - 1 Channel after bin mix'),
            (5, 'Mode 5 - raw co-added ADC I and Q data'),]

    def read_data_mode(self):
        return self.read_int('data_mode_selector')
    
    def read_bram(self):
        out = []
        for addr in xrange(128):
            self.write_int('bin_buffer_addr', addr)
            out.append(self.read_int('bin_buffer_dout'))
        return out

    def read_valid_channels(self):
        bram = self.read_bram()
        out = []
        for k in xrange(len(bram)):
            if bram[k] & (1 << 9):
                out.append(k)
        return out
        
    def read_number_of_channels_streamed(self):
        cnt = 0
        for addr in xrange(128):
            self.write_int('bin_buffer_addr', addr)
            if self.read_int('bin_buffer_dout') & (1 << 9):
                cnt += 1
        return cnt
        
    def read_max_streamed_channel(self):
        return 128
        
    def write_data_mode(self, mode):
        # 0x0005 - 16-bit signed real
        # 0x0006 - 32-bit signed real
        # 0x0016 - 32-bit signed complex
        packetType = 0x00
        packetVersion = 0x00

        if mode == 0: # FRDM, always all 128 channels
            numChannels = 128
            flags = 0x0005
            packetVersion = 0x01
        elif mode == 1: # accumulator output, up to 128 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > 128:
                raise Exception('%d channels set to stream but must have 1 - 128')
            flags = 0x0016
        elif mode == 2: # post-pfb, up to 64 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > 64:
                raise Exception('%d channels set to stream but must have 1 - 64')
            flags = 0x0016
        elif mode == 3: # arctan1, up to 128 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > 128:
                raise Exception('%d channels set to stream but must have 1 - 128')
            flags = 0x0005
        elif mode == 4: # post bin-mix, post-fir, 1 channel only
            # xxx should we check or report value of register indicating which channel?
            numChannels = 1
            flags = 0x0016
        elif mode == 5: # ADC co-added
            numChannels = 2
            flags = 0x0005
        
        word_len =1 << (flags & 0x3)
        if flags & 0b10000:
            bytes_per_sample = word_len * 2
        else:
            bytes_per_sample = word_len

        max_num_bytes = 8000
        sampPerChannel = int(max_num_bytes/bytes_per_sample/numChannels)
        frameSize = numChannels * sampPerChannel * bytes_per_sample / 8
        frameIncrement = sampPerChannel
        packetFrameSettings = frameIncrement << 16 | frameSize << 0

        #print(bytes_per_sample, frameSize, sampPerChannel)

        self.write_int('data_enable', 0)
        self.write_int('reset_tengb', 1)
        self.write_int('data_mode_selector', mode)
        self.write_int('data_packetType', packetType)
        self.write_int('data_packetVersion', packetVersion)
        self.write_int('data_channelCount', numChannels)
        self.write_int('data_channelSamp', sampPerChannel)
        self.write_int('data_flags', flags)
        self.write_int('data_packetFrameSettings', packetFrameSettings)
        
        if mode == 5:
            self.write_int('reset_core', 1)
            self.write_int('reset_tengb', 0)
            self.write_int('data_enable', 1)
            self.write_int('reset_core', 0)
        else:
            self.write_int('data_enable', 0)
            self.write_int('reset_tengb', 1)
            self.write_int('reset_core', 1)
            self.write_int('reset_tengb', 0)
            self.write_int('reset_core', 0)
            self.write_int('data_enable', 1)
    
    def read_data_mode_channel(self):
        return self.read_int('data_dm4_chan_select')
    
    def write_data_mode_channel(self, ch):
        return self.write_int('data_dm4_chan_select', ch)
    
    def read_centering(self):
        return self.read_int('center_translate_enable') and self.read_int('center_rotate_enable')

    def write_centering(self, val):
        self.write_int('center_translate_enable', val)
        self.write_int('center_rotate_enable', val)

    def read_flux_ramp_freq(self):
        return self.read_int('info_fluxramp_rate')

    def write_flux_ramp_freq(self, val):
        return self.write_int('info_fluxramp_rate', val)

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        return self.fpga.listdev()

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        #print('dsp.write_int', name, value)
        self.fpga.write_int(name, value)

    def take_data(self, npack, fr, fs=2e6, twos=True):
        return take_data(self.dsp_name, npack, fr, fs=fs, twos=twos)

    def power_up(self, firmware):
        '''Program firmware'''
        self.fpga.progdev(firmware)

        '''Reset the DACs for proper operation'''
        self.write_int('reset_dac', 1)
        self.write_int('reset_dac', 0)

        '''Calibrate both of the QDR memory banks'''
        self.qdr0.qdr_cal(verbosity=1)
        self.qdr1.qdr_cal(verbosity=1)

        '''Get the Tengbe ready'''
        (dest_ip_str, dest_port, source_ip_str, source_port) = get_udp_config(self.dsp_name)
        dest_ip = struct.unpack("!L", socket.inet_aton(dest_ip_str))[0]
        source_ip = struct.unpack("!L", socket.inet_aton(source_ip_str))[0]
        mac_base = (2 << 40) + (2 << 32)
        self.fpga.tap_start('tap3', 'tengbe_gbe0', mac_base + source_ip, source_ip, source_port)
        self.write_int('tengbe_dest_ip', dest_ip)
        self.write_int('tengbe_dest_port', dest_port)
        time.sleep(7)  # sleep for a bit so it can build the routing table
        
        '''The FFT rails when in direct loop back and a 0.25 scale for one tone.'''
        '''bits indicate which FFT butterflies get bit shifts'''
        self.write_int('pfb_fft_shift0', 0x2c)
        self.write_int('pfb_fft_shift1', 0x2c)
        
        '''Pulse free running sync to syncronize the PFB, FFT, bin_buffer counters, QDR1_address counter'''
        self.write_int('free_run_sync', 0)
        self.write_int('free_run_sync', 1)
        self.write_int('free_run_sync', 0)

        self.write_data_mode(5)

        self.fpga.write_int('bin_mix_enable', 1)
        self.fpga.write_int('fine_fir_enable', 1)

        self.write_demodulation(31, 15, 125e3)
        print('Initialization Complete')

    # Copied from roach2_32channel module because slightly different than 32-channel case
    def prog_chan_center(self, channel, x_not, y_not):
        x0_fw = int(x_not / 2.0**4)
        y0_fw = int(y_not / 2.0**4)
        x0y0_packed = ((x0_fw & 0xFFFF) << 16) | (y0_fw & 0xFFFF)
        self.write_int('center_translate_din', x0y0_packed)
        self.write_int('center_translate_wr_addr', channel)
        self.write_int('center_translate_wr_en', 0)
        self.write_int('center_translate_wr_en', 1)
        self.write_int('center_translate_wr_en', 0)

        if (x_not == 0):
            x_rot = 0
        else:
            x_rot = int(-x_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        if (y_not == 0):
            y_rot = 0
        else:
            y_rot = int(y_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        xy_rot_packed = ((x_rot & 0xFFFF) << 16) | (y_rot & 0xFFFF)
        self.write_int('center_rotate_din', xy_rot_packed)
        self.write_int('center_rotate_wr_addr', channel)
        self.write_int('center_rotate_wr_en', 0)
        self.write_int('center_rotate_wr_en', 1)
        self.write_int('center_rotate_wr_en', 0)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)


class R2_32ChannelPFB(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self._const_sampleRate = 256.0  # Msps
        self._const_dac_dds_bitwidth = 24
        self.nchan = 32
        self.nbins = 128  # 2**7
        self.dac_lut_len = 2**16
        self.mix_lut_len = 2**15

    def read_number_of_channels(self):
        return self.nchan

    def read_channel(self, channel):
         # xxx actually not a valid method to call
        return (0.0, 0.0, 0.0,
                0.0, 0.0, 0.0,
                0.0, 0.0)

    def write_channel(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        '''This always writes the DAC/DDC DDSs'''
        #print('write_channel.128 parms', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset)

        (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq)
        #print('tone', ch_num, f_dac, f_ddc_mix, amp)

        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta

        #self.box.prog_chan_ddc(freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, ch_num)
        #self.box.prog_chan_power(amp, ch_num)

        # The "step_phase" variable determines the phase difference between the
        # two DDSs that drive the DAC. These DDSs are generated at 256 MHz, but
        # sent in alternating 512 MHz clock cycles. This allows us to generate
        # tones with the DDSs up to 256 MHz. But you must apply a
        # frequency-dependent phase offset between them.
        pinc_dac = int(f_dac/1e6 * 2**self._const_dac_dds_bitwidth / self._const_sampleRate)
        pinc_ddc = int(f_ddc_mix/1e6 * 2**self._const_dac_dds_bitwidth / self._const_sampleRate)

        step_phase = 180.0*(f_dac/1e6)/self._const_sampleRate 
        poff_dac_I0 = int(dac_theta_I * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_I1 = int((dac_theta_I + step_phase) * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q0 = int(dac_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q1 = int((dac_theta_Q + step_phase) * 2**self._const_dac_dds_bitwidth / 360)

        poff_ddc_Q = int(ddc_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_ddc_I = int(ddc_theta_I * 2**self._const_dac_dds_bitwidth / 360)

        # The largest amplitude is always equal to the amp parameter. The ratio
        # of I to Q is equal to IQ_rat
        k = int(((2 ** 15) - 1) * amp)
        if IQ_rat > 1.0:
            k_I = k
            k_Q = k/IQ_rat
        else:
            k_I = k*IQ_rat
            k_Q = k

        self.write_int('dac_dds_kI', k_I)
        self.write_int('dac_dds_kQ', k_Q)
        self.write_int('dac_dds_pinc', pinc_dac)
        self.write_int('dac_dds_pof_I0', poff_dac_I0)
        self.write_int('dac_dds_pof_I1', poff_dac_I1)
        self.write_int('dac_dds_pof_Q0', poff_dac_Q0)
        self.write_int('dac_dds_pof_Q1', poff_dac_Q1)
        self.write_int('dac_dds_valid', 0)
        self.write_int('dac_dds_valid', 1)
        self.write_int('dac_dds_valid', 0)

        self.write_int('bin_mix_dds_pinc', pinc_ddc)
        self.write_int('bin_mix_dds_pof_I', poff_ddc_I)
        self.write_int('bin_mix_dds_pof_Q', poff_ddc_Q)
        self.write_int('bin_mix_dds_valid', 0)
        self.write_int('bin_mix_dds_valid', 1)
        self.write_int('bin_mix_dds_valid', 0)

        self.write_bram([ch_num], fmult, [freq])

        return f_dac

    def get_base_fres(self):
        if(self.dac_lut_len == 0):
            print("Software wants Fres before asking firmware what the LUT length is")
            return 512e6/512e6
        else:
            dac_fres = 512e6/self.dac_lut_len
            mix_fres = 512e6/self.nbins*2/(self.mix_lut_len/self.nchan) # 2 is because there are two FFTs in parallel
            if(dac_fres > mix_fres):
                return dac_fres
            else:
                return mix_fres
    
    def calculate_freqs(self, fmult, freq):
        f_desired = freq*1e6
        f_res = self.get_base_fres()*fmult
        f_dac = f_res*np.around(f_desired/f_res)
        pfb_bin = int(np.around(f_dac/(512e6/self.nbins)))
        f_ddc_mix = -(f_dac - pfb_bin*(512e6/self.nbins))
        return (f_dac, f_ddc_mix, pfb_bin)

    def generate_IQ(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, round_method='around'):
        '''private helper'''
        t_qdr = np.linspace(0, self.dac_lut_len - 1, self.dac_lut_len)
        t_mix = np.linspace(0, self.mix_lut_len/self.nchan - 1, self.mix_lut_len/self.nchan)
        I_dac = np.zeros_like(t_qdr)
        Q_dac = np.zeros_like(t_qdr)
        I_mix = np.zeros(self.dac_lut_len)
        Q_mix = np.zeros_like(I_mix)
        for k in xrange(len(ch_num)):
            (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq[k])

            print('tone', k, ch_num[k], f_dac, f_ddc_mix, amp[k], up_phase_offset[k], up_iq_delta[k], down_phase_offset[k], down_iq_delta[k])
            
            # Following lines are useful for testing
            #(f_mod, _, _) = self.calculate_freqs(1.0, 0.010*(k+1))
            #IQ_dac = amp[k] * np.exp(1j * (2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k])/180 * np.pi)) * np.exp(1j * 2 * np.pi * f_mod * t_qdr/512e6)
            #I_dac += np.real(IQ_dac)
            #Q_dac += np.imag(IQ_dac)

            # The largest amplitude is always equal to the amp parameter. The ratio
            # of I to Q is equal to IQ_rat
            if IQ_rat[k] > 1.0:
                amp_I = amp[k]
                amp_Q = amp[k]/IQ_rat[k]
            else:
                amp_I = amp[k]*IQ_rat[k]
                amp_Q = amp[k]

            I_dac += amp_I * np.cos(2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k])/180 * np.pi)
            Q_dac += amp_Q * np.sin(2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k] + up_iq_delta[k])/180 * np.pi)
            
            for i in xrange(self.mix_lut_len/self.nchan):
                I_mix[i*self.nchan+ch_num[k]] = np.cos(2 * np.pi * f_ddc_mix * t_mix[i]/(512/self.nbins*1e6*2) + (down_phase_offset[k])/180 * np.pi)
                Q_mix[i*self.nchan+ch_num[k]] = np.sin(2 * np.pi * f_ddc_mix * t_mix[i]/(512/self.nbins*1e6*2) + (down_phase_offset[k] + down_iq_delta[k])/180 * np.pi)
            
        def round(v, lim):
            v *= lim
            v[v >  lim] =  lim
            v[v < -lim] = -lim
            if round_method == 'around':
                return np.around(v).astype('int16')
            else:
                return v.astype('int16')
        I_clipped = len(I_dac[I_dac > 1.0]) + len(I_dac[I_dac < -1.0])
        Q_clipped = len(Q_dac[Q_dac > 1.0]) + len(Q_dac[Q_dac < -1.0])
        print('num clipped I %d (%f %%) ' % (I_clipped, 100.0 * I_clipped/len(I_dac)))
        print('num clipped Q %d (%f %%) ' % (Q_clipped, 100.0 * Q_clipped/len(Q_dac)))
        
        I_dac = round(I_dac, 2**15-1)
        Q_dac = round(Q_dac, 2**15-1)

        # We use 2**14 here instead of 2**15 to keep the overall size of the
        # resonance arc within the bit depth of the the bin mix. John Gard
        # can explain this better.
        # TODO: But can I explain this? Will have to use on a cryostat to verify
        # A hint here is that the DDS is full range 16 bit
        I_mix = round(I_mix, 2**14-1)
        Q_mix = round(Q_mix, 2**14-1)

        return (I_dac, Q_dac, I_mix, Q_mix)

    def write_all_channels(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        
        #
        # Setup QDR for DAC and DDC mix
        #
        (I_dac, Q_dac, I_mix, Q_mix) = self.generate_IQ(ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset)
        lut_packed_I = ''
        lut_packed_Q = ''
        for i in range(len(I_dac)/2):
            I_temp0 = struct.pack('>h', I_dac[2 * i])
            I_temp1 = struct.pack('>h', I_dac[2 * i + 1])
            Q_temp0 = struct.pack('>h', Q_dac[2 * i])
            Q_temp1 = struct.pack('>h', Q_dac[2 * i + 1])
            lut_packed_I += I_temp1 + I_temp0
            lut_packed_Q += Q_temp1 + Q_temp0

        print('begin DAC LUT I write')
        self.write_int('dac_select_qdr_ndds', 1)  #Select the LUT as the DAC driver
        self.write_int('dac_qdr_enable', 0)  #Stop Reading to the LUT from the Firmware side
        self.fpga.blindwrite('dac_I_BRAM', lut_packed_I, 0)
        print('end DAC LUT I write')
        print('begin DAC LUT Q write')
        self.fpga.blindwrite('dac_Q_BRAM', lut_packed_Q, 0)
        self.write_int('dac_qdr_enable', 1)
        print('end DAC LUT I write')

        lut_packed_mix = ''
        for i in range(len(I_mix)/2):
            I_temp0 = struct.pack('>h', I_mix[i])
            Q_temp0 = struct.pack('>h', Q_mix[i])
            lut_packed_mix += Q_temp0 + I_temp0

        print('begin LUT Mix write')
        self.fpga.blindwrite('bin_mix_lut_BRAM', lut_packed_mix, 0)
        print('end LUT Mix write')
        
        self.write_int('free_run_sync', 0)
        self.write_int('free_run_sync', 1)
        self.write_int('free_run_sync', 0)
        
        self.write_int('bin_mix_enable', 1)
        self.write_int('fine_fir_enable', 1)
        self.write_int('bin_mix_select_qdr_ndds', 1)

        self.write_bram(ch_num, fmult, freq)

        print("Write LUTs Done")

    def write_bram(self, ch_num, fmult, freq):
        #
        # Setup BRAM that maps channels to PFB bins
        #

        # First write all zeroes to the BRAM to ensure that it is truly zero
        # (It retains between firmware programming but not power cycles)
        self.write_int('bin_buffer_din', 0x0000)
        self.write_int('bin_buffer_wr_en', 0)
        for addr in range(self.nchan):
            self.write_int('bin_buffer_wr_en', 0)
            self.write_int('bin_buffer_addr', addr)
            self.write_int('bin_buffer_wr_en', 1)

        # Now write new BRAM value
        for k in xrange(len(freq)):
            (_, _, pfb_bin) = self.calculate_freqs(fmult, freq[k])
            bin_buffer_din = (pfb_bin & 0x7F) | 1 << 9
            self.write_int('bin_buffer_din', bin_buffer_din)
            self.write_int('bin_buffer_addr', ch_num[k])
            self.write_int('bin_buffer_wr_en', 0)
            self.write_int('bin_buffer_wr_en', 1)
            self.write_int('bin_buffer_wr_en', 0)
            
        # set tengbe stuff for new channel settings. The only thing this will
        # actually change are the channel counts and packet size
        self.write_data_mode(self.read_data_mode())
        
    def reset_tones(self):
        # xxx commented out for now
        pass
        #self.box.prog_dds()

    def read_demodulation(self):
        blanking_start = self.read_int('acc_blanking_start')
        blanking_stop = self.read_int('acc_blanking_stop')
        pinc = self.read_int('fr_mix_pinc')

        bitwidth = 32
        freq = pinc * self._const_sampleRate * 1e6 / 2**bitwidth

        return (blanking_start, blanking_stop, freq)
   
    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency):
        bitwidth = 32
        pinc = (mix_frequency/1e6 * 2**bitwidth / self._const_sampleRate)

        self.write_int('acc_blanking_start', blanking_start)
        self.write_int('acc_blanking_stop', blanking_stop)
        self.write_int('fr_mix_pinc', int(pinc))
        self.write_int('acc_reset', 0)
        self.write_int('acc_reset', 1)
        self.write_int('acc_reset', 0)

    def get_data_modes(self):
        return [
            (0, 'Mode 0 - 32 Channel Flux Ramp Demod Output'),
            (1, 'Mode 1 - 1-32 Channel Accumulator Output'),
            (2, 'Mode 2 - 1-16 Channel after PFB'),
            (3, 'Mode 3 - 1-32 Channel data after arctan1'),
            (4, 'Mode 4 - 1 Channel after bin mix'),
            (5, 'Mode 5 - Raw co-added ADC I and Q data'),]

    def read_data_mode(self):
        return self.read_int('data_mode_selector')
    
    def read_bram(self):
        out = []
        for addr in xrange(self.nchan):
            self.write_int('bin_buffer_addr', addr)
            out.append(self.read_int('bin_buffer_dout'))
        return out

    def read_valid_channels(self):
        bram = self.read_bram()
        out = []
        for k in xrange(len(bram)):
            if bram[k] & (1 << 9):
                out.append(k)
        return out
        
    def read_number_of_channels_streamed(self):
        cnt = 0
        for addr in xrange(self.nchan):
            self.write_int('bin_buffer_addr', addr)
            if self.read_int('bin_buffer_dout') & (1 << 9):
                cnt += 1
        return cnt
        
    def read_max_streamed_channel(self):
        return self.nchan
        
    def write_data_mode(self, mode):
        # 0x0005 - 16-bit signed real
        # 0x0006 - 32-bit signed real
        # 0x0016 - 32-bit signed complex
        packetType = 0x00
        packetVersion = 0x00

        if mode == 0: # FRDM, always all 32 channels
            numChannels = self.nchan
            flags = 0x0005
            packetVersion = 0x01
        elif mode == 1: # accumulator output, up to 32 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > self.nchan:
                raise Exception('%d channels set to stream but must have 1 - 32')
            flags = 0x0016
        elif mode == 2: # post-pfb, up to 16 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > self.nchan:
                raise Exception('%d channels set to stream but must have 1 - 16')
            flags = 0x0016
        elif mode == 3: # arctan1, up to 32 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > self.nchan:
                raise Exception('%d channels set to stream but must have 1 - 32')
            flags = 0x0005
        elif mode == 4: # post bin-mix, post-fir, 1 channel only
            # xxx should we check or report value of register indicating which channel?
            numChannels = 1
            flags = 0x0016
        elif mode == 5: # ADC co-added
            numChannels = 2
            flags = 0x0005
        
        word_len =1 << (flags & 0x3)
        if flags & 0b10000:
            bytes_per_sample = word_len * 2
        else:
            bytes_per_sample = word_len

        max_num_bytes = 8000
        sampPerChannel = int(max_num_bytes/bytes_per_sample/numChannels)
        frameSize = numChannels * sampPerChannel * bytes_per_sample / 8
        frameIncrement = sampPerChannel
        packetFrameSettings = frameIncrement << 16 | frameSize << 0

        #print(bytes_per_sample, frameSize, sampPerChannel)

        self.write_int('data_enable', 0)
        self.write_int('reset_tengb', 1)
        self.write_int('data_mode_selector', mode)
        self.write_int('data_packetType', packetType)
        self.write_int('data_packetVersion', packetVersion)
        self.write_int('data_channelCount', numChannels)
        self.write_int('data_channelSamp', sampPerChannel)
        self.write_int('data_flags', flags)
        self.write_int('data_packetFrameSettings', packetFrameSettings)
        
        if mode == 5:
            self.write_int('reset_core', 1)
            self.write_int('reset_tengb', 0)
            self.write_int('data_enable', 1)
            self.write_int('reset_core', 0)
        else:
            self.write_int('data_enable', 0)
            self.write_int('reset_tengb', 1)
            self.write_int('reset_core', 1)
            self.write_int('reset_tengb', 0)
            self.write_int('reset_core', 0)
            self.write_int('data_enable', 1)
    
    def read_data_mode_channel(self):
        return self.read_int('data_dm4_chan_select')
    
    def write_data_mode_channel(self, ch):
        return self.write_int('data_dm4_chan_select', ch)
    
    def read_centering(self):
        return self.read_int('center_translate_enable') and self.read_int('center_rotate_enable')

    def write_centering(self, val):
        self.write_int('center_translate_enable', val)
        self.write_int('center_rotate_enable', val)

    def read_flux_ramp_freq(self):
        return self.read_int('info_fluxramp_rate')

    def write_flux_ramp_freq(self, val):
        return self.write_int('info_fluxramp_rate', val)

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        regs = self.fpga.listdev()
        return regs

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        #print('dsp.write_int', name, value)
        self.fpga.write_int(name, value)

    def take_data(self, npack, fr, fs=8e6, twos=True):
        if(fr == 0):
            raise Exception("Please set a flux ramp frequency in the GUI")
        return take_data(self.dsp_name, npack, fr, fs=fs, twos=twos)

    def power_up(self, firmware):
        '''Program firmware'''
        self.fpga.progdev(firmware)

        '''Reset the DACs for proper operation'''
        self.write_int('reset_dac', 1)
        self.write_int('reset_dac', 0)

        '''Get the Tengbe ready'''
        (dest_ip_str, dest_port, source_ip_str, source_port) = get_udp_config(self.dsp_name)
        print("dsprc " + str(self.dsp_name))
        print(" Firmware Bof : " + str(firmware))
        print("    source_ip : " + source_ip_str)
        print("  source_port : " + str(source_port))
        print("  dest_ip_str : " + dest_ip_str)
        print("    dest_port : " + str(dest_port))

        dest_ip = struct.unpack("!L", socket.inet_aton(dest_ip_str))[0]
        source_ip = struct.unpack("!L", socket.inet_aton(source_ip_str))[0]
        mac_base = (2 << 40) + (2 << 32)
        self.fpga.tap_start('tap3', 'tengbe_gbe0', mac_base + source_ip, source_ip, source_port)
        self.write_int('tengbe_dest_ip', dest_ip)
        self.write_int('tengbe_dest_port', dest_port)
        time.sleep(7)  # sleep for a bit so it can build the routing table
        
        '''Set ADC/DAC Flip from config file'''
        (adc_flip, dac_flip) = get_fw_config(self.dsp_name)
        print("dsprc " + str(self.dsp_name))
        print("  dac_flip_IQ : " + str(dac_flip))
        print("  adc_flip_IQ : " + str(adc_flip))
        self.write_int("dac_flip_IQ", dac_flip)
        self.write_int("adc_flip_IQ", adc_flip)

        '''The FFT rails when in direct loop back and a 0.25 scale for one tone.'''
        '''bits indicate which FFT butterflies get bit shifts'''
        # TODO: Can probably change this since we lost a stage in the FFT
        # self.write_int('pfb_fft_shift0', 0x2c)
        # self.write_int('pfb_fft_shift1', 0x2c)
        self.write_int('pfb_fft_shift0', 0x0C)
        self.write_int('pfb_fft_shift1', 0x0C)
        
        '''Pulse free running sync to syncronize the PFB, FFT, bin_buffer counters, QDR1_address counter'''
        self.write_int('free_run_sync', 0)
        self.write_int('free_run_sync', 1)
        self.write_int('free_run_sync', 0)

        self.write_data_mode(5)

        self.fpga.write_int('bin_mix_enable', 0)
        self.fpga.write_int('fine_fir_enable', 0)

        self.write_demodulation(31, 15, 128e3)
        
        '''Read firmware parameters'''
        self.dac_lut_len = self.fpga.read_int("firmware_dac_lut_len")
        self.mix_lut_len = self.fpga.read_int("firmware_mix_lut_len")
        self.nbins = self.fpga.read_int("firmware_fft_bins")
        self.nchan = self.fpga.read_int("firmware_num_chan")
        self.dec_factor = self.fpga.read_int("firmware_chan_dec_factor")
        print("Firmware Information")
        print("  DAC LUT Length : " + str(self.dac_lut_len) + " samples")
        print("  Mix LUT Length : " + str(self.mix_lut_len) + " samples")
        print("        FFT Bins : " + str(self.nbins))
        print(" Number Channels : " + str(self.nchan))
        print(" Channel Decimation factor from 512 MHz : " + str(self.dec_factor))
        print('Initialization Complete')

    # Copied from roach2_32channel module because slightly different than 32-channel case
    def prog_chan_center(self, channel, x_not, y_not):
        x0_fw = int(x_not / 2.0**4)
        y0_fw = int(y_not / 2.0**4)
        x0y0_packed = ((x0_fw & 0xFFFF) << 16) | (y0_fw & 0xFFFF)
        self.write_int('center_translate_din', x0y0_packed)
        self.write_int('center_translate_wr_addr', channel)
        self.write_int('center_translate_wr_en', 0)
        self.write_int('center_translate_wr_en', 1)
        self.write_int('center_translate_wr_en', 0)

        # TODO: Verify rotate scaling actually works with real data
        if (x_not == 0):
            x_rot = 0
        else:
            x_rot = int(-x_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        if (y_not == 0):
            y_rot = 0
        else:
            y_rot = int(y_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        xy_rot_packed = ((x_rot & 0xFFFF) << 16) | (y_rot & 0xFFFF)
        self.write_int('center_rotate_din', xy_rot_packed)
        self.write_int('center_rotate_wr_addr', channel)
        self.write_int('center_rotate_wr_en', 0)
        self.write_int('center_rotate_wr_en', 1)
        self.write_int('center_rotate_wr_en', 0)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)


class R2_128ChannelPFB(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self._const_sampleRate = 256.0  # Msps
        self._const_dac_dds_bitwidth = 24
        self.nchan = 128
        self.nbins = 512  # 2**7
        self.dac_lut_len = 2**16
        self.mix_lut_len = 2**15

    def read_number_of_channels(self):
        return self.nchan

    def read_channel(self, channel):
         # xxx actually not a valid method to call
        return (0.0, 0.0, 0.0,
                0.0, 0.0, 0.0,
                0.0, 0.0)

    def write_channel(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        '''This always writes the DAC/DDC DDSs'''
        #print('write_channel.128 parms', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset)

        (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq)
        #print('tone', ch_num, f_dac, f_ddc_mix, amp)

        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta

        #self.box.prog_chan_ddc(freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, ch_num)
        #self.box.prog_chan_power(amp, ch_num)

        # Note that we multiply the frequencies by -1 here. This is due to the way that
        # the dds is defined in firmware.
        #
        # The "step_phase" variable determines the phase difference between the
        # two DDSs that drive the DAC. These DDSs are generated at 256 MHz, but
        # sent in alternating 512 MHz clock cycles. This allows us to generate
        # tones with the DDSs up to 256 MHz. But you must apply a
        # frequency-dependent phase offset between them.
        pinc_dac = int(f_dac/1e6 * 2**self._const_dac_dds_bitwidth / self._const_sampleRate)
        pinc_ddc = int(f_ddc_mix/1e6 * 2**self._const_dac_dds_bitwidth / self._const_sampleRate)

        step_phase = 180.0*(f_dac/1e6)/self._const_sampleRate 
        poff_dac_I0 = int(dac_theta_I * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_I1 = int((dac_theta_I + step_phase) * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q0 = int(dac_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q1 = int((dac_theta_Q + step_phase) * 2**self._const_dac_dds_bitwidth / 360)

        poff_ddc_Q = int(ddc_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_ddc_I = int(ddc_theta_I * 2**self._const_dac_dds_bitwidth / 360)

        # The largest amplitude is always equal to the amp parameter. The ratio
        # of I to Q is equal to IQ_rat
        k = int(((2 ** 15) - 1) * amp)
        if IQ_rat > 1.0:
            k_I = k
            k_Q = k/IQ_rat
        else:
            k_I = k*IQ_rat
            k_Q = k

        self.write_int('dac_dds_kI', k_I)
        self.write_int('dac_dds_kQ', k_Q)
        self.write_int('dac_dds_pinc', pinc_dac)
        self.write_int('dac_dds_pof_I0', poff_dac_I0)
        self.write_int('dac_dds_pof_I1', poff_dac_I1)
        self.write_int('dac_dds_pof_Q0', poff_dac_Q0)
        self.write_int('dac_dds_pof_Q1', poff_dac_Q1)
        self.write_int('dac_dds_valid', 0)
        self.write_int('dac_dds_valid', 1)
        self.write_int('dac_dds_valid', 0)

        self.write_int('bin_mix_dds_pinc', pinc_ddc)
        self.write_int('bin_mix_dds_pof_I', poff_ddc_I)
        self.write_int('bin_mix_dds_pof_Q', poff_ddc_Q)
        self.write_int('bin_mix_dds_valid', 0)
        self.write_int('bin_mix_dds_valid', 1)
        self.write_int('bin_mix_dds_valid', 0)

        self.write_bram([ch_num], fmult, [freq])

        return f_dac

    def get_base_fres(self):
        if(self.dac_lut_len == 0):
            print("Software wants Fres before asking firmware what the LUT length is")
            return 512e6/512e6
        else:
            dac_fres = 512e6/self.dac_lut_len
            mix_fres = 512e6/self.nbins*2/(self.mix_lut_len/self.nchan) # 2 is because there are two FFTs in parallel
            if(dac_fres > mix_fres):
                return dac_fres
            else:
                return mix_fres
    
    def calculate_freqs(self, fmult, freq):
        f_desired = freq*1e6
        f_res = self.get_base_fres()*fmult
        f_dac = f_res*np.around(f_desired/f_res)
        pfb_bin = int(np.around(f_dac/(512e6/self.nbins)))
        f_ddc_mix = -(f_dac - pfb_bin*(512e6/self.nbins))
        return (f_dac, f_ddc_mix, pfb_bin)

    def generate_IQ(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, round_method='around'):
        '''private helper'''
        t_qdr = np.linspace(0, self.dac_lut_len - 1, self.dac_lut_len)
        t_mix = np.linspace(0, self.mix_lut_len/self.nchan - 1, self.mix_lut_len/self.nchan)
        I_dac = np.zeros_like(t_qdr)
        Q_dac = np.zeros_like(t_qdr)
        I_mix = np.zeros(self.dac_lut_len)
        Q_mix = np.zeros_like(I_mix)
        for k in xrange(len(ch_num)):
            (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq[k])

            print('tone', k, ch_num[k], f_dac, f_ddc_mix, amp[k], up_phase_offset[k], up_iq_delta[k], down_phase_offset[k], down_iq_delta[k])
            
            # Following lines are useful for testing
            #(f_mod, _, _) = self.calculate_freqs(1.0, 0.010*(k+1))
            #IQ_dac = amp[k] * np.exp(1j * (2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k])/180 * np.pi)) * np.exp(1j * 2 * np.pi * f_mod * t_qdr/512e6)
            #I_dac += np.real(IQ_dac)
            #Q_dac += np.imag(IQ_dac)

            # The largest amplitude is always equal to the amp parameter. The ratio
            # of I to Q is equal to IQ_rat
            if IQ_rat[k] > 1.0:
                amp_I = amp[k]
                amp_Q = amp[k]/IQ_rat[k]
            else:
                amp_I = amp[k]*IQ_rat[k]
                amp_Q = amp[k]

            I_dac += amp_I * np.cos(2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k])/180 * np.pi)
            Q_dac += amp_Q * np.sin(2 * np.pi * f_dac * t_qdr/512e6 + (up_phase_offset[k] + up_iq_delta[k])/180 * np.pi)
            
            for i in xrange(self.mix_lut_len/self.nchan):
                I_mix[i*self.nchan+ch_num[k]] = np.cos(2 * np.pi * f_ddc_mix * t_mix[i]/(512/self.nbins*1e6*2) + (down_phase_offset[k])/180 * np.pi)
                Q_mix[i*self.nchan+ch_num[k]] = np.sin(2 * np.pi * f_ddc_mix * t_mix[i]/(512/self.nbins*1e6*2) + (down_phase_offset[k] + down_iq_delta[k])/180 * np.pi)
            
        def round(v, lim):
            v *= lim
            v[v >  lim] =  lim
            v[v < -lim] = -lim
            if round_method == 'around':
                return np.around(v).astype('int16')
            else:
                return v.astype('int16')
        I_clipped = len(I_dac[I_dac > 1.0]) + len(I_dac[I_dac < -1.0])
        Q_clipped = len(Q_dac[Q_dac > 1.0]) + len(Q_dac[Q_dac < -1.0])
        print('num clipped I %d (%f %%) ' % (I_clipped, 100.0 * I_clipped/len(I_dac)))
        print('num clipped Q %d (%f %%) ' % (Q_clipped, 100.0 * Q_clipped/len(Q_dac)))
        
        I_dac = round(I_dac, 2**15-1)
        Q_dac = round(Q_dac, 2**15-1)

        # We use 2**14 here instead of 2**15 to keep the overall size of the
        # resonance arc within the bit depth of the the bin mix. John Gard
        # can explain this better.
        # TODO: But can I explain this? Will have to use on a cryostat to verify
        # A hint here is that the DDS is full range 16 bit
        I_mix = round(I_mix, 2**14-1)
        Q_mix = round(Q_mix, 2**14-1)

        return (I_dac, Q_dac, I_mix, Q_mix)

    def write_all_channels(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        
        #
        # Setup QDR for DAC and DDC mix
        #
        (I_dac, Q_dac, I_mix, Q_mix) = self.generate_IQ(ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset)
        lut_packed_I = ''
        lut_packed_Q = ''
        for i in range(len(I_dac)/2):
            I_temp0 = struct.pack('>h', I_dac[2 * i])
            I_temp1 = struct.pack('>h', I_dac[2 * i + 1])
            Q_temp0 = struct.pack('>h', Q_dac[2 * i])
            Q_temp1 = struct.pack('>h', Q_dac[2 * i + 1])
            lut_packed_I += I_temp1 + I_temp0
            lut_packed_Q += Q_temp1 + Q_temp0

        print('begin DAC LUT I write')
        self.write_int('dac_select_qdr_ndds', 1)  #Select the LUT as the DAC driver
        self.write_int('dac_qdr_enable', 0)  #Stop Reading to the LUT from the Firmware side
        self.fpga.blindwrite('dac_I_BRAM', lut_packed_I, 0)
        print('end DAC LUT I write')
        print('begin DAC LUT Q write')
        self.fpga.blindwrite('dac_Q_BRAM', lut_packed_Q, 0)
        self.write_int('dac_qdr_enable', 1)
        print('end DAC LUT I write')

        lut_packed_mix = ''
        for i in range(len(I_mix)/2):
            I_temp0 = struct.pack('>h', I_mix[i])
            Q_temp0 = struct.pack('>h', Q_mix[i])

            lut_packed_mix += Q_temp0 + I_temp0

        print('begin LUT Mix write')
        self.fpga.blindwrite('bin_mix_lut_BRAM', lut_packed_mix, 0)
        print('end LUT Mix write')
        
        self.write_int('free_run_sync', 0)
        self.write_int('free_run_sync', 1)
        self.write_int('free_run_sync', 0)
        
        self.write_int('bin_mix_enable', 1)
        self.write_int('fine_fir_enable', 1)
        self.write_int('bin_mix_select_qdr_ndds', 1)

        self.write_bram(ch_num, fmult, freq)

        print("Write LUTs Done")

    def write_bram(self, ch_num, fmult, freq):
        #
        # Setup BRAM that maps channels to PFB bins
        #

        # First write all zeroes to the BRAM to ensure that it is truly zero
        # (It retains between firmware programming but not power cycles)
        self.write_int('bin_buffer_din', 0x0000)
        self.write_int('bin_buffer_wr_en', 0)
        for addr in range(self.nchan):
            self.write_int('bin_buffer_wr_en', 0)
            self.write_int('bin_buffer_addr', addr)
            self.write_int('bin_buffer_wr_en', 1)

        # Now write new BRAM value
        for k in xrange(len(freq)):
            (_, _, pfb_bin) = self.calculate_freqs(fmult, freq[k])
            bin_buffer_din = (pfb_bin & 0x7F) | 1 << 9
            self.write_int('bin_buffer_din', bin_buffer_din)
            self.write_int('bin_buffer_addr', ch_num[k])
            self.write_int('bin_buffer_wr_en', 0)
            self.write_int('bin_buffer_wr_en', 1)
            self.write_int('bin_buffer_wr_en', 0)
            
        # set tengbe stuff for new channel settings. The only thing this will
        # actually change are the channel counts and packet size
        self.write_data_mode(self.read_data_mode())
        
    def reset_tones(self):
        # xxx commented out for now
        pass
        #self.box.prog_dds()

    def read_demodulation(self):
        blanking_start = self.read_int('acc_blanking_start')
        blanking_stop = self.read_int('acc_blanking_stop')
        pinc = self.read_int('fr_mix_pinc')

        bitwidth = 32
        freq = pinc * self._const_sampleRate * 1e6 / 2**bitwidth

        return (blanking_start, blanking_stop, freq)
   
    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency):
        bitwidth = 32
        pinc = (mix_frequency/1e6 * 2**bitwidth / self._const_sampleRate)

        self.write_int('acc_blanking_start', blanking_start)
        self.write_int('acc_blanking_stop', blanking_stop)
        self.write_int('fr_mix_pinc', int(pinc))
        self.write_int('acc_reset', 0)
        self.write_int('acc_reset', 1)
        self.write_int('acc_reset', 0)

    def get_data_modes(self):
        return [
            (0, 'Mode 0 - 128 Channel Flux Ramp Demod Output'),
            (1, 'Mode 1 - 1-128 Channel Accumulator Output'),
            (2, 'Mode 2 - 1-16 Channel after PFB'),
            (3, 'Mode 3 - 1-128 Channel data after arctan1'),
            (4, 'Mode 4 - 1 Channel after bin mix'),
            (5, 'Mode 5 - Raw co-added ADC I and Q data'),]

    def read_data_mode(self):
        return self.read_int('data_mode_selector')
    
    def read_bram(self):
        out = []
        for addr in xrange(self.nchan):
            self.write_int('bin_buffer_addr', addr)
            out.append(self.read_int('bin_buffer_dout'))
        return out

    def read_valid_channels(self):
        bram = self.read_bram()
        out = []
        for k in xrange(len(bram)):
            if bram[k] & (1 << 9):
                out.append(k)
        return out
        
    def read_number_of_channels_streamed(self):
        cnt = 0
        for addr in xrange(self.nchan):
            self.write_int('bin_buffer_addr', addr)
            if self.read_int('bin_buffer_dout') & (1 << 9):
                cnt += 1
        return cnt
        
    def read_max_streamed_channel(self):
        return self.nchan
        
    def write_data_mode(self, mode):
        # 0x0005 - 16-bit signed real
        # 0x0006 - 32-bit signed real
        # 0x0016 - 32-bit signed complex
        packetType = 0x00
        packetVersion = 0x00

        if mode == 0: # FRDM, always all 32 channels
            numChannels = self.nchan
            flags = 0x0005
            packetVersion = 0x01
        elif mode == 1: # accumulator output, up to 32 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > self.nchan:
                raise Exception('%d channels set to stream but must have 1 - 32')
            flags = 0x0016
        elif mode == 2: # post-pfb, up to 16 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > self.nchan:
                raise Exception('%d channels set to stream but must have 1 - 16')
            flags = 0x0016
        elif mode == 3: # arctan1, up to 32 channels
            numChannels = self.read_number_of_channels_streamed()
            if numChannels < 1 or numChannels > self.nchan:
                raise Exception('%d channels set to stream but must have 1 - 32')
            flags = 0x0005
        elif mode == 4: # post bin-mix, post-fir, 1 channel only
            # xxx should we check or report value of register indicating which channel?
            numChannels = 1
            flags = 0x0016
        elif mode == 5: # ADC co-added
            numChannels = 2
            flags = 0x0005
        
        word_len =1 << (flags & 0x3)
        if flags & 0b10000:
            bytes_per_sample = word_len * 2
        else:
            bytes_per_sample = word_len

        max_num_bytes = 8000
        sampPerChannel = int(max_num_bytes/bytes_per_sample/numChannels)
        frameSize = numChannels * sampPerChannel * bytes_per_sample / 8
        frameIncrement = sampPerChannel
        packetFrameSettings = frameIncrement << 16 | frameSize << 0

        #print(bytes_per_sample, frameSize, sampPerChannel)

        self.write_int('data_enable', 0)
        self.write_int('reset_tengb', 1)
        self.write_int('data_mode_selector', mode)
        self.write_int('data_packetType', packetType)
        self.write_int('data_packetVersion', packetVersion)
        self.write_int('data_channelCount', numChannels)
        self.write_int('data_channelSamp', sampPerChannel)
        self.write_int('data_flags', flags)
        self.write_int('data_packetFrameSettings', packetFrameSettings)
        
        if mode == 5:
            self.write_int('reset_core', 1)
            self.write_int('reset_tengb', 0)
            self.write_int('data_enable', 1)
            self.write_int('reset_core', 0)
        else:
            self.write_int('data_enable', 0)
            self.write_int('reset_tengb', 1)
            self.write_int('reset_core', 1)
            self.write_int('reset_tengb', 0)
            self.write_int('reset_core', 0)
            self.write_int('data_enable', 1)
    
    def read_data_mode_channel(self):
        return self.read_int('data_dm4_chan_select')
    
    def write_data_mode_channel(self, ch):
        return self.write_int('data_dm4_chan_select', ch)
    
    def read_centering(self):
        return self.read_int('center_translate_enable') and self.read_int('center_rotate_enable')

    def write_centering(self, val):
        self.write_int('center_translate_enable', val)
        self.write_int('center_rotate_enable', val)

    def read_flux_ramp_freq(self):
        return self.read_int('info_fluxramp_rate')

    def write_flux_ramp_freq(self, val):
        return self.write_int('info_fluxramp_rate', val)

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        regs = self.fpga.listdev()
        return regs

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        #print('dsp.write_int', name, value)
        self.fpga.write_int(name, value)

    def take_data(self, npack, fr, fs=2e6, twos=True):
        if(fr == 0):
            raise Exception("Please set the flux ramp frequnecy in the GUI")
        return take_data(self.dsp_name, npack, fr, fs=fs, twos=twos)

    def power_up(self, firmware):
        '''Program firmware'''
        self.fpga.progdev(firmware)

        '''Reset the DACs for proper operation'''
        self.write_int('reset_dac', 1)
        self.write_int('reset_dac', 0)

        '''Get the Tengbe ready'''
        (dest_ip_str, dest_port, source_ip_str, source_port) = get_udp_config(self.dsp_name)
        print("dsprc " + str(self.dsp_name))
        print(" Firmware Bof : " + str(firmware))
        print("    source_ip : " + source_ip_str)
        print("  source_port : " + str(source_port))
        print("  dest_ip_str : " + dest_ip_str)
        print("    dest_port : " + str(dest_port))

        dest_ip = struct.unpack("!L", socket.inet_aton(dest_ip_str))[0]
        source_ip = struct.unpack("!L", socket.inet_aton(source_ip_str))[0]
        mac_base = (2 << 40) + (2 << 32)
        self.fpga.tap_start('tap3', 'tengbe_gbe0', mac_base + source_ip, source_ip, source_port)
        self.write_int('tengbe_dest_ip', dest_ip)
        self.write_int('tengbe_dest_port', dest_port)
        time.sleep(7)  # sleep for a bit so it can build the routing table
        
        '''Set ADC/DAC Flip from config file'''
        (adc_flip, dac_flip) = get_fw_config(self.dsp_name)
        print("dsprc " + str(self.dsp_name))
        print("  dac_flip_IQ : " + str(dac_flip))
        print("  adc_flip_IQ : " + str(adc_flip))
        self.write_int("dac_flip_IQ", dac_flip)
        self.write_int("adc_flip_IQ", adc_flip)

        '''The FFT rails when in direct loop back and a 0.25 scale for one tone.'''
        '''bits indicate which FFT butterflies get bit shifts'''
        # TODO: Tuning parameter to tweek, needs to be tested on a testbed system
        self.write_int('pfb_fft_shift0', 0x0C)
        self.write_int('pfb_fft_shift1', 0x0C)
        
        '''Pulse free running sync to syncronize the PFB, FFT, bin_buffer counters, QDR1_address counter'''
        self.write_int('free_run_sync', 0)
        self.write_int('free_run_sync', 1)
        self.write_int('free_run_sync', 0)

        self.write_data_mode(5)

        self.fpga.write_int('bin_mix_enable', 0)
        self.fpga.write_int('fine_fir_enable', 0)

        self.write_demodulation(31, 15, 128e3)
        
        '''Read firmware parameters'''
        self.dac_lut_len = self.fpga.read_int("firmware_dac_lut_len")
        self.mix_lut_len = self.fpga.read_int("firmware_mix_lut_len")
        self.nbins = self.fpga.read_int("firmware_fft_bins")
        self.nchan = self.fpga.read_int("firmware_num_chan")
        self.dec_factor = self.fpga.read_int("firmware_chan_dec_factor")
        print("Firmware Information")
        print("  DAC LUT Length : " + str(self.dac_lut_len) + " samples")
        print("  Mix LUT Length : " + str(self.mix_lut_len) + " samples")
        print("        FFT Bins : " + str(self.nbins))
        print(" Number Channels : " + str(self.nchan))
        print(" Channel Decimation factor from 512 MHz : " + str(self.dec_factor))
        print('Initialization Complete')

    # Copied from roach2_32channel module because slightly different than 32-channel case
    def prog_chan_center(self, channel, x_not, y_not):
        x0_fw = int(x_not / 2.0**4)
        y0_fw = int(y_not / 2.0**4)
        x0y0_packed = ((x0_fw & 0xFFFF) << 16) | (y0_fw & 0xFFFF)
        self.write_int('center_translate_din', x0y0_packed)
        self.write_int('center_translate_wr_addr', channel)
        self.write_int('center_translate_wr_en', 0)
        self.write_int('center_translate_wr_en', 1)
        self.write_int('center_translate_wr_en', 0)

        # TODO: Verify rotate scaling actually works with real data
        if (x_not == 0):
            x_rot = 0
        else:
            x_rot = int(-x_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        if (y_not == 0):
            y_rot = 0
        else:
            y_rot = int(y_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        xy_rot_packed = ((x_rot & 0xFFFF) << 16) | (y_rot & 0xFFFF)
        self.write_int('center_rotate_din', xy_rot_packed)
        self.write_int('center_rotate_wr_addr', channel)
        self.write_int('center_rotate_wr_en', 0)
        self.write_int('center_rotate_wr_en', 1)
        self.write_int('center_rotate_wr_en', 0)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)
