from abc import ABCMeta, abstractmethod, abstractproperty
import socket, struct, time, string, subprocess

import numpy as np

from corr import katcp_wrapper

import roach2_data as r2

import roach2NIST
import if_board
import tenGbEthernet
import qdr

#
# Supported types of firmware
# 
FW_UNKNOWN = 0
FW_128_CHAN = 1
FW_32_CHAN = 2
FW_16_CHAN = 3
FW_AC_BIAS = 4

FW_TYPES = [FW_UNKNOWN, FW_128_CHAN, FW_32_CHAN, FW_16_CHAN, FW_AC_BIAS]
FW_DESCS = ['', '128 Channel', '32 Channel', '16 Channel', 'AC Bias']

def read_firmware_type(dsp_name):
    '''Try to figure out what type of firmware is running on the roach.'''
    fpga = get_fpga(dsp_name)
    time.sleep(0.1)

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

def get_dsp(dsp_name):
    fw_type = read_firmware_type(dsp_name)
    if fw_type == FW_128_CHAN:
        return R2_128Channel(dsp_name)
    elif fw_type == FW_32_CHAN:
        return R2_32Channel(dsp_name)
    elif fw_type == FW_16_CHAN:
        return R2_16Channel(dsp_name)
    elif fw_type == FW_AC_BIAS:
        return R2_ACBias(dsp_name)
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

def default_calib_filename(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    return config['%s.calib' % dsp_name]

def default_phasematrix(dsp_name):
    dsp_name = string.lower(str(dsp_name))
    config = r2.read_tune_file('/etc/dsprc')
    return config['%s.phasematrix' % dsp_name]

class DSPInterface:
    __metaclass__ = ABCMeta

    @abstractmethod
    def read_number_of_channels(self):
        pass
    
    @abstractmethod
    def program_channel(self, ch_num, frequency, amplitude, iq_phase_diff, phase_offset):
        '''Configure the channelizer for a particular channel.
        
        Arguments:
        ch_num        -- the channel to configure
        frequency     -- the channel's frequency in MHz, before upconversion
        amplitude     -- the amplitude of the generated tones, as a fraction of the
                         DAC's full-scale value (i.e., this is a number between 0
                         and 1 inclusive)
        iq_phase_diff -- the phase difference between the generated I and Q channels
        phase_offset  -- a phase offset to be applied to both I and Q channels
        '''
        pass


    @abstractmethod
    def reset_tones(self):
        '''Reset the tone generation. Should be called after configuring the channels'''
        pass

    @abstractmethod
    def write_demodulation(self, mix_frequency, start_sample, end_sample):
        '''Configure flux-ramp demodulation.
        
        Arguments:
        mix_frequency -- The frequency of the sine/cosine waves to mix with, in Hz
        start_sample  -- The first sample over which to sum
        end_sample    -- The last sample over which to sum
        '''
        pass

    @abstractmethod
    def read_demodulation(self):
        '''Reads configuration of flux-ramp demodulation.

        Returns a tuple containing the 3 values (in same order) that are passed into
        write_demodulation()
        '''

    @abstractmethod
    def program_centering(self, ch_num, x0, y0, foo, bar):
        '''Configure resonance circle centering and rotation for a particular channel.

        Arguments:
        ch_num -- the channel to configure
        x0     -- The x coordinate of the center of the resonance circle
        y0     -- The y coordinate of the center of the resonance circle
        ???    -- 
        ???    -- 
        '''
        pass

    @abstractmethod
    def get_data_modes(self):
        '''Return a list of possible data modes, along with text descriptions.

        Returns a tuple. The first element contains an array of values to use
        to program the data modes. The second contains a list of strings with
        descriptions of the data modes.
        '''
        pass

    @abstractmethod
    def program_data_mode(self, mode):
        '''Place the firmware into a particular data mode.

        Arguments:
        mode -- The mode to set; this should be one of the values returned by
                the get_data_modes() method.
        '''
        pass

    @abstractmethod
    def enable_centering(self, enable):
        '''Enable/disable resonance circule centering.'''
        pass

    @abstractmethod
    def enable_roatation(self, enable):
        '''Enable/disable resonance circule rotation.'''
        pass
    
    @abstractmethod
    def list_registers(self):
        '''Returns a list of register names supported by the firmware'''
        pass

    @abstractmethod
    def read_int(self, name):
        '''Read a value from a firmware register'''
        pass
    
    @abstractmethod
    def write_int(self, name, value):
        '''Sets a firmware register

        Arguments:
        name  -- The register name
        value -- The value to set (a signed 32-bit integer)'''
        pass
    
class R2_4Channel(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self.box = roach2NIST.Roach2NIST(self.fpga)
        self.tenGbe = tenGbEthernet.TenGbEthernet(self.fpga)
        self.ifBoard = if_board.IF_Board(self.fpga)

    def program_channel(self, ch_num, frequency, amplitude, iq_phase_diff, phase_offset):
        pass

    def reset_tones(self):
        self.fpga.write_int('dds_valid', 0)
        self.fpga.write_int('dds_valid', 1)
        self.fpga.write_int('dds_valid', 0)
        self.fpga.write_int('dds_ddc_valid', 0)
        self.fpga.write_int('dds_ddc_valid', 1)
        self.fpga.write_int('dds_ddc_valid', 0)
        
    def read_demodulation(self):
        #num = self.fpga.read_int('acc_channel_count')
        mix_frequency = self.fpga.read_uint('fr_mix_pinc0') / 2.0**32 * 249.65e6
        blanking_start = int(self.fpga.read_int('acc_blanking_start')/32)
        blanking_stop = int(self.fpga.read_int('acc_blanking_stop')/32)
        return (mix_frequency, blanking_start, blanking_stop)

    def write_demodulation(self, mix_frequency, start_sample, end_sample):
        #self.fpga.write_int('acc_channel_count', num)
        self.fpga.write_int('acc_blanking_start', 32*start_sample)
        self.fpga.write_int('acc_blanking_stop', 32*end_sample)

        if(mix_frequency > 128e6):
            # xxx should raise exception or something
            return 'The maximum frequency is 128MHz'

        bitwidth = 32
        samplefreq = 256.00e6

        pinc = (freqHz * 2**bitwidth / samplefreq)

        self.fpga.write_int('fr_mix_pinc0', int(pinc))
        self.fpga.write_int('fr_mix_config_valid', 0)
        self.fpga.write_int('fr_mix_config_valid', 1)
        self.fpga.write_int('fr_mix_config_valid', 0)

    def program_centering(self, ch_num, x0, y0, foo, bar):
        pass

    def get_data_modes(self):
        pass

    def program_data_mode(self, mode):
        pass

    def enable_centering(self, enable):
        pass

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        return self.fpga.listdev()

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        self.fpga.write_int(name, value)

    def power_up(self):
        self.fpga.progdev('if_board.bof')
        #self.ifBoard.progAdcClock2(512e6)
        self.ifBoard.progAdcClock2(499.3e6)
        self.ifBoard.muxes(1, 0, 0, 0, 1)
        
        #self.fpga.progdev(self.ui.cb_firmware.currentText())
        #self.ifBoard.progAdcClock2(512e6)
        self.ifBoard.progAdcClock2(499.3e6)
        self.ifBoard.muxes(1,0,0,0,1)
        self.tenGbe.configurePort()
        self.ui.cb_data_mode.setCurrentIndex(4)
        self.box.progFRDMDataPacketizer(4)

        self.fpga.write_int('acc_channel_count', 4)
        self.fpga.write_int('acc_blanking_start', 158)
        self.fpga.write_int('acc_blanking_stop', 54)
        self.box.progFRMix(153728.49)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)

class R2_Dummy(object):
    def __init__(self):
        self.registers = {}
        self.registers['DDC_chan0_dds_ddc_pinc'] = 1454007
        self.registers['DDC_chan0_k'] = 32767
        self.registers['DDC_chan0_pinc_dac'] = 1454007
        self.registers['DDC_chan0_pof_dac_I'] = 8388608
        self.registers['DDC_chan0_pof_dac_Q'] = 209715
        self.registers['DDC_chan0_pof_ddc_I'] = 8388608
        self.registers['DDC_chan0_pof_ddc_Q'] = 0
        self.registers['DDC_chan0_valid_ddc_dds'] = 0
        self.registers['DDC_chan10_dds_ddc_pinc'] = 0
        self.registers['DDC_chan10_k'] = 0
        self.registers['DDC_chan10_pinc_dac'] = 0
        self.registers['DDC_chan10_pof_dac_I'] = 0
        self.registers['DDC_chan10_pof_dac_Q'] = 0
        self.registers['DDC_chan10_pof_ddc_I'] = 0
        self.registers['DDC_chan10_pof_ddc_Q'] = 0
        self.registers['DDC_chan10_valid_ddc_dds'] = 0
        self.registers['DDC_chan11_dds_ddc_pinc'] = 0
        self.registers['DDC_chan11_k'] = 0
        self.registers['DDC_chan11_pinc_dac'] = 0
        self.registers['DDC_chan11_pof_dac_I'] = 0
        self.registers['DDC_chan11_pof_dac_Q'] = 0
        self.registers['DDC_chan11_pof_ddc_I'] = 0
        self.registers['DDC_chan11_pof_ddc_Q'] = 0
        self.registers['DDC_chan11_valid_ddc_dds'] = 0
        self.registers['DDC_chan12_dds_ddc_pinc'] = 0
        self.registers['DDC_chan12_k'] = 0
        self.registers['DDC_chan12_pinc_dac'] = 0
        self.registers['DDC_chan12_pof_dac_I'] = 0
        self.registers['DDC_chan12_pof_dac_Q'] = 0
        self.registers['DDC_chan12_pof_ddc_I'] = 0
        self.registers['DDC_chan12_pof_ddc_Q'] = 0
        self.registers['DDC_chan12_valid_ddc_dds'] = 0
        self.registers['DDC_chan13_dds_ddc_pinc'] = 0
        self.registers['DDC_chan13_k'] = 0
        self.registers['DDC_chan13_pinc_dac'] = 0
        self.registers['DDC_chan13_pof_dac_I'] = 0
        self.registers['DDC_chan13_pof_dac_Q'] = 0
        self.registers['DDC_chan13_pof_ddc_I'] = 0
        self.registers['DDC_chan13_pof_ddc_Q'] = 0
        self.registers['DDC_chan13_valid_ddc_dds'] = 0
        self.registers['DDC_chan14_dds_ddc_pinc'] = 0
        self.registers['DDC_chan14_k'] = 0
        self.registers['DDC_chan14_pinc_dac'] = 0
        self.registers['DDC_chan14_pof_dac_I'] = 0
        self.registers['DDC_chan14_pof_dac_Q'] = 0
        self.registers['DDC_chan14_pof_ddc_I'] = 0
        self.registers['DDC_chan14_pof_ddc_Q'] = 0
        self.registers['DDC_chan14_valid_ddc_dds'] = 0
        self.registers['DDC_chan15_dds_ddc_pinc'] = 0
        self.registers['DDC_chan15_k'] = 0
        self.registers['DDC_chan15_pinc_dac'] = 0
        self.registers['DDC_chan15_pof_dac_I'] = 0
        self.registers['DDC_chan15_pof_dac_Q'] = 0
        self.registers['DDC_chan15_pof_ddc_I'] = 0
        self.registers['DDC_chan15_pof_ddc_Q'] = 0
        self.registers['DDC_chan15_valid_ddc_dds'] = 0
        self.registers['DDC_chan16_dds_ddc_pinc'] = 0
        self.registers['DDC_chan16_k'] = 0
        self.registers['DDC_chan16_pinc_dac'] = 0
        self.registers['DDC_chan16_pof_dac_I'] = 0
        self.registers['DDC_chan16_pof_dac_Q'] = 0
        self.registers['DDC_chan16_pof_ddc_I'] = 0
        self.registers['DDC_chan16_pof_ddc_Q'] = 0
        self.registers['DDC_chan16_valid_ddc_dds'] = 0
        self.registers['DDC_chan17_dds_ddc_pinc'] = 0
        self.registers['DDC_chan17_k'] = 0
        self.registers['DDC_chan17_pinc_dac'] = 0
        self.registers['DDC_chan17_pof_dac_I'] = 0
        self.registers['DDC_chan17_pof_dac_Q'] = 0
        self.registers['DDC_chan17_pof_ddc_I'] = 0
        self.registers['DDC_chan17_pof_ddc_Q'] = 0
        self.registers['DDC_chan17_valid_ddc_dds'] = 0
        self.registers['DDC_chan18_dds_ddc_pinc'] = 0
        self.registers['DDC_chan18_k'] = 0
        self.registers['DDC_chan18_pinc_dac'] = 0
        self.registers['DDC_chan18_pof_dac_I'] = 0
        self.registers['DDC_chan18_pof_dac_Q'] = 0
        self.registers['DDC_chan18_pof_ddc_I'] = 0
        self.registers['DDC_chan18_pof_ddc_Q'] = 0
        self.registers['DDC_chan18_valid_ddc_dds'] = 0
        self.registers['DDC_chan19_dds_ddc_pinc'] = 0
        self.registers['DDC_chan19_k'] = 0
        self.registers['DDC_chan19_pinc_dac'] = 0
        self.registers['DDC_chan19_pof_dac_I'] = 0
        self.registers['DDC_chan19_pof_dac_Q'] = 0
        self.registers['DDC_chan19_pof_ddc_I'] = 0
        self.registers['DDC_chan19_pof_ddc_Q'] = 0
        self.registers['DDC_chan19_valid_ddc_dds'] = 0
        self.registers['DDC_chan1_dds_ddc_pinc'] = 1454007
        self.registers['DDC_chan1_k'] = 0
        self.registers['DDC_chan1_pinc_dac'] = 1454007
        self.registers['DDC_chan1_pof_dac_I'] = 8388608
        self.registers['DDC_chan1_pof_dac_Q'] = 209715
        self.registers['DDC_chan1_pof_ddc_I'] = 8388608
        self.registers['DDC_chan1_pof_ddc_Q'] = 93206
        self.registers['DDC_chan1_valid_ddc_dds'] = 0
        self.registers['DDC_chan20_dds_ddc_pinc'] = 0
        self.registers['DDC_chan20_k'] = 0
        self.registers['DDC_chan20_pinc_dac'] = 0
        self.registers['DDC_chan20_pof_dac_I'] = 0
        self.registers['DDC_chan20_pof_dac_Q'] = 0
        self.registers['DDC_chan20_pof_ddc_I'] = 0
        self.registers['DDC_chan20_pof_ddc_Q'] = 0
        self.registers['DDC_chan20_valid_ddc_dds'] = 0
        self.registers['DDC_chan21_dds_ddc_pinc'] = 0
        self.registers['DDC_chan21_k'] = 0
        self.registers['DDC_chan21_pinc_dac'] = 0
        self.registers['DDC_chan21_pof_dac_I'] = 0
        self.registers['DDC_chan21_pof_dac_Q'] = 0
        self.registers['DDC_chan21_pof_ddc_I'] = 0
        self.registers['DDC_chan21_pof_ddc_Q'] = 0
        self.registers['DDC_chan21_valid_ddc_dds'] = 0
        self.registers['DDC_chan22_dds_ddc_pinc'] = 0
        self.registers['DDC_chan22_k'] = 0
        self.registers['DDC_chan22_pinc_dac'] = 0
        self.registers['DDC_chan22_pof_dac_I'] = 0
        self.registers['DDC_chan22_pof_dac_Q'] = 0
        self.registers['DDC_chan22_pof_ddc_I'] = 0
        self.registers['DDC_chan22_pof_ddc_Q'] = 0
        self.registers['DDC_chan22_valid_ddc_dds'] = 0
        self.registers['DDC_chan23_dds_ddc_pinc'] = 0
        self.registers['DDC_chan23_k'] = 0
        self.registers['DDC_chan23_pinc_dac'] = 0
        self.registers['DDC_chan23_pof_dac_I'] = 0
        self.registers['DDC_chan23_pof_dac_Q'] = 0
        self.registers['DDC_chan23_pof_ddc_I'] = 0
        self.registers['DDC_chan23_pof_ddc_Q'] = 0
        self.registers['DDC_chan23_valid_ddc_dds'] = 0
        self.registers['DDC_chan24_dds_ddc_pinc'] = 0
        self.registers['DDC_chan24_k'] = 0
        self.registers['DDC_chan24_pinc_dac'] = 0
        self.registers['DDC_chan24_pof_dac_I'] = 0
        self.registers['DDC_chan24_pof_dac_Q'] = 0
        self.registers['DDC_chan24_pof_ddc_I'] = 0
        self.registers['DDC_chan24_pof_ddc_Q'] = 0
        self.registers['DDC_chan24_valid_ddc_dds'] = 0
        self.registers['DDC_chan25_dds_ddc_pinc'] = 0
        self.registers['DDC_chan25_k'] = 0
        self.registers['DDC_chan25_pinc_dac'] = 0
        self.registers['DDC_chan25_pof_dac_I'] = 0
        self.registers['DDC_chan25_pof_dac_Q'] = 0
        self.registers['DDC_chan25_pof_ddc_I'] = 0
        self.registers['DDC_chan25_pof_ddc_Q'] = 0
        self.registers['DDC_chan25_valid_ddc_dds'] = 0
        self.registers['DDC_chan26_dds_ddc_pinc'] = 0
        self.registers['DDC_chan26_k'] = 0
        self.registers['DDC_chan26_pinc_dac'] = 0
        self.registers['DDC_chan26_pof_dac_I'] = 0
        self.registers['DDC_chan26_pof_dac_Q'] = 0
        self.registers['DDC_chan26_pof_ddc_I'] = 0
        self.registers['DDC_chan26_pof_ddc_Q'] = 0
        self.registers['DDC_chan26_valid_ddc_dds'] = 0
        self.registers['DDC_chan27_dds_ddc_pinc'] = 0
        self.registers['DDC_chan27_k'] = 0
        self.registers['DDC_chan27_pinc_dac'] = 0
        self.registers['DDC_chan27_pof_dac_I'] = 0
        self.registers['DDC_chan27_pof_dac_Q'] = 0
        self.registers['DDC_chan27_pof_ddc_I'] = 0
        self.registers['DDC_chan27_pof_ddc_Q'] = 0
        self.registers['DDC_chan27_valid_ddc_dds'] = 0
        self.registers['DDC_chan28_dds_ddc_pinc'] = 0
        self.registers['DDC_chan28_k'] = 0
        self.registers['DDC_chan28_pinc_dac'] = 0
        self.registers['DDC_chan28_pof_dac_I'] = 0
        self.registers['DDC_chan28_pof_dac_Q'] = 0
        self.registers['DDC_chan28_pof_ddc_I'] = 0
        self.registers['DDC_chan28_pof_ddc_Q'] = 0
        self.registers['DDC_chan28_valid_ddc_dds'] = 0
        self.registers['DDC_chan29_dds_ddc_pinc'] = 0
        self.registers['DDC_chan29_k'] = 0
        self.registers['DDC_chan29_pinc_dac'] = 0
        self.registers['DDC_chan29_pof_dac_I'] = 0
        self.registers['DDC_chan29_pof_dac_Q'] = 0
        self.registers['DDC_chan29_pof_ddc_I'] = 0
        self.registers['DDC_chan29_pof_ddc_Q'] = 0
        self.registers['DDC_chan29_valid_ddc_dds'] = 0
        self.registers['DDC_chan2_dds_ddc_pinc'] = 1454007
        self.registers['DDC_chan2_k'] = 0
        self.registers['DDC_chan2_pinc_dac'] = 1454007
        self.registers['DDC_chan2_pof_dac_I'] = 8388608
        self.registers['DDC_chan2_pof_dac_Q'] = 209715
        self.registers['DDC_chan2_pof_ddc_I'] = 8388608
        self.registers['DDC_chan2_pof_ddc_Q'] = -93207
        self.registers['DDC_chan2_valid_ddc_dds'] = 0
        self.registers['DDC_chan30_dds_ddc_pinc'] = 0
        self.registers['DDC_chan30_k'] = 0
        self.registers['DDC_chan30_pinc_dac'] = 0
        self.registers['DDC_chan30_pof_dac_I'] = 0
        self.registers['DDC_chan30_pof_dac_Q'] = 0
        self.registers['DDC_chan30_pof_ddc_I'] = 0
        self.registers['DDC_chan30_pof_ddc_Q'] = 0
        self.registers['DDC_chan30_valid_ddc_dds'] = 0
        self.registers['DDC_chan31_dds_ddc_pinc'] = 131
        self.registers['DDC_chan31_k'] = 0
        self.registers['DDC_chan31_pinc_dac'] = 131
        self.registers['DDC_chan31_pof_dac_I'] = 0
        self.registers['DDC_chan31_pof_dac_Q'] = 0
        self.registers['DDC_chan31_pof_ddc_I'] = 0
        self.registers['DDC_chan31_pof_ddc_Q'] = 0
        self.registers['DDC_chan31_valid_ddc_dds'] = 0
        self.registers['DDC_chan3_dds_ddc_pinc'] = 0
        self.registers['DDC_chan3_k'] = 0
        self.registers['DDC_chan3_pinc_dac'] = 0
        self.registers['DDC_chan3_pof_dac_I'] = 0
        self.registers['DDC_chan3_pof_dac_Q'] = 0
        self.registers['DDC_chan3_pof_ddc_I'] = 0
        self.registers['DDC_chan3_pof_ddc_Q'] = 0
        self.registers['DDC_chan3_valid_ddc_dds'] = 0
        self.registers['DDC_chan4_dds_ddc_pinc'] = 0
        self.registers['DDC_chan4_k'] = 0
        self.registers['DDC_chan4_pinc_dac'] = 0
        self.registers['DDC_chan4_pof_dac_I'] = 0
        self.registers['DDC_chan4_pof_dac_Q'] = 0
        self.registers['DDC_chan4_pof_ddc_I'] = 0
        self.registers['DDC_chan4_pof_ddc_Q'] = 0
        self.registers['DDC_chan4_valid_ddc_dds'] = 0
        self.registers['DDC_chan5_dds_ddc_pinc'] = 0
        self.registers['DDC_chan5_k'] = 0
        self.registers['DDC_chan5_pinc_dac'] = 0
        self.registers['DDC_chan5_pof_dac_I'] = 0
        self.registers['DDC_chan5_pof_dac_Q'] = 0
        self.registers['DDC_chan5_pof_ddc_I'] = 0
        self.registers['DDC_chan5_pof_ddc_Q'] = 0
        self.registers['DDC_chan5_valid_ddc_dds'] = 0
        self.registers['DDC_chan6_dds_ddc_pinc'] = 0
        self.registers['DDC_chan6_k'] = 0
        self.registers['DDC_chan6_pinc_dac'] = 0
        self.registers['DDC_chan6_pof_dac_I'] = 0
        self.registers['DDC_chan6_pof_dac_Q'] = 0
        self.registers['DDC_chan6_pof_ddc_I'] = 0
        self.registers['DDC_chan6_pof_ddc_Q'] = 0
        self.registers['DDC_chan6_valid_ddc_dds'] = 0
        self.registers['DDC_chan7_dds_ddc_pinc'] = 0
        self.registers['DDC_chan7_k'] = 0
        self.registers['DDC_chan7_pinc_dac'] = 0
        self.registers['DDC_chan7_pof_dac_I'] = 0
        self.registers['DDC_chan7_pof_dac_Q'] = 0
        self.registers['DDC_chan7_pof_ddc_I'] = 0
        self.registers['DDC_chan7_pof_ddc_Q'] = 0
        self.registers['DDC_chan7_valid_ddc_dds'] = 0
        self.registers['DDC_chan8_dds_ddc_pinc'] = 0
        self.registers['DDC_chan8_k'] = 0
        self.registers['DDC_chan8_pinc_dac'] = 0
        self.registers['DDC_chan8_pof_dac_I'] = 0
        self.registers['DDC_chan8_pof_dac_Q'] = 0
        self.registers['DDC_chan8_pof_ddc_I'] = 0
        self.registers['DDC_chan8_pof_ddc_Q'] = 0
        self.registers['DDC_chan8_valid_ddc_dds'] = 0
        self.registers['DDC_chan9_dds_ddc_pinc'] = 0
        self.registers['DDC_chan9_k'] = 0
        self.registers['DDC_chan9_pinc_dac'] = 0
        self.registers['DDC_chan9_pof_dac_I'] = 0
        self.registers['DDC_chan9_pof_dac_Q'] = 0
        self.registers['DDC_chan9_pof_ddc_I'] = 0
        self.registers['DDC_chan9_pof_ddc_Q'] = 0
        self.registers['DDC_chan9_valid_ddc_dds'] = 0
        self.registers['DDC_dac_dds_valid'] = 0
        self.registers['acc_acc_reset'] = 0
        self.registers['acc_blanking_start'] = 187776
        self.registers['acc_blanking_stop'] = 22592
        self.registers['center_rotate_din'] = -2050939408
        self.registers['center_rotate_enable'] = 1
        self.registers['center_rotate_wr_addr'] = 2
        self.registers['center_rotate_wr_en'] = 0
        self.registers['center_sync_delay'] = 0
        self.registers['center_sync_extend_en'] = 0
        self.registers['center_translate_din'] = -159318770
        self.registers['center_translate_enable'] = 1
        self.registers['center_translate_wr_addr'] = 2
        self.registers['center_translate_wr_en'] = 0
        self.registers['data_channelCount'] = 32
        self.registers['data_channelSamp'] = 31
        self.registers['data_enable'] = 1
        self.registers['data_flags'] = 22
        self.registers['data_packetFrameSettings'] = 2032608
        self.registers['data_packetType'] = 0
        self.registers['data_packetVersion'] = 0
        self.registers['data_selector'] = 2
        self.registers['firmware_data_modes'] = 6
        self.registers['firmware_ddc_dec_factor'] = 64
        self.registers['firmware_ddc_form'] = 1
        self.registers['firmware_fr_dds'] = 0
        self.registers['firmware_num_channels'] = 32
        self.registers['firmware_tone_dds'] = 0
        self.registers['firmware_version_major'] = 7
        self.registers['firmware_version_minor'] = 0
        self.registers['firmware_version_sub_minor'] = 2
        self.registers['fr_mix_config_valid'] = 0
        self.registers['fr_mix_pinc0'] = 52002
        self.registers['if_board_control'] = 0
        self.registers['if_board_data'] = 0
        self.registers['if_board_start'] = 0
        self.registers['info_fluxramp_rate'] = 0
        self.registers['info_fluxramp_vpp'] = 0
        self.registers['info_ifBoard_atten_in'] = 0
        self.registers['info_ifBoard_atten_out'] = 0
        self.registers['info_ifBoard_clk_reg0'] = 0
        self.registers['info_ifBoard_clk_reg1'] = 0
        self.registers['info_ifBoard_clk_reg2'] = 0
        self.registers['info_ifBoard_clk_reg3'] = 0
        self.registers['info_ifBoard_clk_reg4'] = 0
        self.registers['info_ifBoard_lo_reg0'] = 0
        self.registers['info_ifBoard_lo_reg1'] = 0
        self.registers['info_ifBoard_lo_reg2'] = 0
        self.registers['info_ifBoard_lo_reg3'] = 0
        self.registers['info_ifBoard_lo_reg4'] = 0
        self.registers['info_ifBoard_muxes'] = 0
        self.registers['reset'] = 0
        self.registers['sfp_gpio_data_ded'] = 0
        self.registers['sfp_gpio_data_in'] = 520
        self.registers['sfp_gpio_data_oe'] = 0
        self.registers['sfp_gpio_data_out'] = 0
        self.registers['sfp_mdio_sel'] = 0
        self.registers['sfp_op_addr'] = 0
        self.registers['sfp_op_data'] = 0
        self.registers['sfp_op_dbg'] = 0
        self.registers['sfp_op_dbg1'] = 305419896
        self.registers['sfp_op_issue'] = 1
        self.registers['sfp_op_result'] = 0
        self.registers['sfp_op_type'] = 0
        self.registers['sys_board_id'] = -1161953279
        self.registers['sys_clkcounter'] = 326513517
        self.registers['sys_rev'] = 0
        self.registers['sys_rev_rcs'] = 0
        self.registers['sys_scratchpad'] = 305419896
        self.registers['tengbe_dest_ip'] = -1062731007
        self.registers['tengbe_dest_port'] = 60000
        self.registers['tengbe_gbe0'] = 514
        self.registers['tengbe_gbe0'] = 999999
        
        #self.fpga = katcp_wrapper.FpgaClient('192.168.0.137', 7147)

    def read_number_of_channels(self):
        return 8

    def read_channel(self, ch_num):
        return (10.0, 10.0, 0.125, 90.1, 0.0, 89.9, 0.0)

    def write_channel(self, ch_num, frequency, amplitude, up_iq_phase_diff, up_phase_offset, down_iq_phase_diff, down_phase_offset):
        pass

    def reset_tones(self):
        pass

    def read_demodulation(self):
       return (10, 40, 55e3)
   
    def write_demodulation(self, mix_frequency, start_sample, end_sample):
       pass
   
    def program_centering(self, ch_num, x0, y0, foo, bar):
        pass

    def get_data_modes(self):
        pass

    def read_data_mode(self):
        return self.registers['data_selector']
    
    def write_data_mode(self, mode):
        self.registers['data_selector'] = mode

    def read_centering(self):
        return self.registers['center_translate_enable'] and self.registers['center_rotate_enable']

    def write_centering(self, val):
        self.registers['center_translate_enable'] = val
        self.registers['center_rotate_enable'] = val

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        return self.registers.keys()

    def read_int(self, name):
        return self.registers[name]

    def write_int(self, name, value):
        self.registers[name] = value

    def take_data(self, npack, fr):
        return r2.R2Data('1455147464_ttmp', fs=249.65e6/32, fr=1e3)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)

import roach2_32chan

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

    def read_number_of_channels_streamed(self):
        return read_number_of_channels()

    def read_max_streamed_channel(self):
        return read_number_of_channels()

    def read_channel(self, channel):
        # register names
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        str_reg_pinc0 = 'DDC_chan' + str(channel) + '_pinc_dac'
        str_reg_pinc1 = 'DDC_chan' + str(channel) + '_dds_ddc_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'
        str_reg_valid = 'DDC_chan' + str(channel) + '_valid_ddc_dds'

        # Amplitude
        amp = self.fpga.read_int(str_reg_k) / float(2**15 -1)

        # frequencies
        freq_conv = self._const_sampleRate / 2.0**self._const_dac_dds_bitwidth
        freq_up   = self.fpga.read_int(str_reg_pinc0) * freq_conv 
        freq_down = self.fpga.read_int(str_reg_pinc1) * freq_conv
        print str_reg_pinc0, self.fpga.read_int(str_reg_pinc0), self._const_sampleRate, self._const_dac_dds_bitwidth, freq_conv

        # phase angles
        phase_conv = 360.0 / 2.0**self._const_dac_dds_bitwidth
        up_phase_I   = self.fpga.read_int(str_reg_dac_I) * phase_conv
        up_phase_Q   = self.fpga.read_int(str_reg_dac_Q) * phase_conv
        down_phase_I = self.fpga.read_int(str_reg_ddc_I) * phase_conv
        down_phase_Q = self.fpga.read_int(str_reg_ddc_Q) * phase_conv

        return (freq_up, freq_down, amp,
                up_phase_Q - up_phase_I, up_phase_I,
                down_phase_Q - down_phase_I, down_phase_I)

    def get_base_fres(self):
        return 256e6/2**24
    
    def write_channel(self, ch_num, fres_mult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        # note that we ignore IQ_rat, because 32-channel firmware does not support it

        print 'write_channel.32', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset, fres_mult
        freq_Mhz = -freq # sign here is due to the way DDSs are defined in firmware
        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta
        #print 'post', dac_theta_I, dac_theta_Q
        #print 'xxx', self.fpga.read_int('DDC_chan0_pof_dac_I'), self.fpga.read_int('DDC_chan0_pof_dac_Q')
        self.box.prog_chan_ddc(fres_mult, freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, ch_num)
        #print 'xxx', self.fpga.read_int('DDC_chan0_pof_dac_I'), self.fpga.read_int('DDC_chan0_pof_dac_Q')
        self.box.prog_chan_power(amp, ch_num)
        #print 'xxx', self.fpga.read_int('DDC_chan0_pof_dac_I'), self.fpga.read_int('DDC_chan0_pof_dac_Q')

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


import roach2_1chan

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
        #self.fpga.write_int('reset_dac', 8)
        #time.sleep(1)
        #self.fpga.write_int('reset', 0)

class R2_1Channel(object):
    def __init__(self, dsp_name):
        self.dsp_name = dsp_name
        self.fpga = get_fpga(self.dsp_name)
        self.box = roach2_1chan.Roach2NIST(self.fpga)
        self.ifBoard = if_board.IF_Board(self.fpga)
        self._const_sampleRate = 256.0  # Msps
        self._const_dac_dds_bitwidth = 24

    def read_number_of_channels(self):
        return self.box.channel_count

    def read_number_of_channels_streamed(self):
        return self.read_number_of_channels()

    def read_max_streamed_channel(self):
        return self.read_number_of_channels()

    def read_channel(self, channel):
        # register names
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        str_reg_pinc0 = 'DDC_chan' + str(channel) + '_pinc_dac'
        str_reg_pinc1 = 'DDC_chan' + str(channel) + '_dds_ddc_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'
        str_reg_valid = 'DDC_chan' + str(channel) + '_valid_ddc_dds'


        # Amplitude
        amp = self.fpga.read_int(str_reg_k) / float(2**15 -1)

        # frequencies
        freq_conv = self._const_sampleRate / 2.0**self._const_dac_dds_bitwidth
        freq_up   = self.fpga.read_int(str_reg_pinc0) * freq_conv 
        freq_down = self.fpga.read_int(str_reg_pinc1) * freq_conv

        # phase angles
        phase_conv = 360.0 / 2.0**self._const_dac_dds_bitwidth
        up_phase_I   = self.fpga.read_int(str_reg_dac_I) * phase_conv
        up_phase_Q   = self.fpga.read_int(str_reg_dac_Q) * phase_conv
        down_phase_I = self.fpga.read_int(str_reg_ddc_I) * phase_conv
        down_phase_Q = self.fpga.read_int(str_reg_ddc_Q) * phase_conv

        return (freq_up, freq_down, amp,
                up_phase_Q - up_phase_I, up_phase_I,
                down_phase_Q - down_phase_I, down_phase_I)

    def write_channel(self, ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        freq_Mhz = freq
        dac_theta_I = up_phase_offset
        dac_theta_Q = up_phase_offset + up_iq_delta
        ddc_theta_I = down_phase_offset
        ddc_theta_Q = down_phase_offset + down_iq_delta
        self.box.prog_chan_ddc(freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, ch_num)
        self.box.prog_chan_power(amp, ch_num)

    def reset_tones(self):
        self.box.prog_dds()

    def read_demodulation(self):
        blanking_start = self.fpga.read_int('acc_blanking_start')
        blanking_stop = self.fpga.read_int('acc_blanking_stop')
        bitwidth = 32
        samplefreq = 256e6
        pinc = self.fpga.read_int('fr_mix_pinc0')
        freq = pinc *samplefreq / 2**bitwidth

        return (blanking_start, blanking_stop, freq)
   
    def write_demodulation(self, blanking_start, blanking_stop, mix_frequency):
        self.fpga.write_int('acc_blanking_start', blanking_start)
        self.fpga.write_int('acc_blanking_stop', blanking_stop)
        self.box.progFRMix(mix_frequency)

    def get_data_modes(self):
        return [
            (0, 'Mode 0 - 4 Tone Flux Ramp Demod Output'),
            (1, 'Mode 1 - 4 Tone Accumulator Output'),
            (2, 'Mode 2 - 4 Tone FR LO mix'),
            (3, 'Mode 3 - 4 Tone data R and I after arctan1'),
            (4, 'Mode 4 - 4 Tone data R and I after DDC'),
            (5, 'Mode 5 - raw ADC I and Q data')]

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
        print '1 chan'
        return self.fpga.write_int('info_fluxramp_rate', val)

    def enable_roatation(self, enable):
        pass
    
    def list_registers(self):
        return self.fpga.listdev()

    def read_int(self, name):
        return self.fpga.read_int(name)

    def write_int(self, name, value):
        self.fpga.write_int(name, value)

    def take_data(self, npack, fr, fs=128e6, twos=True):
        return take_data(self.dsp_name, npack, fr, fs=fs, twos=twos)

    def power_up(self, firmware):
        # xxx should pass in data mode to set
        self.fpga.progdev('if_board.bof')
        #self.ifBoard.progAdcClock2(512e6)
        self.ifBoard.progAdcClock2(499.3e6)
        self.ifBoard.muxes(1, 0, 0, 0, 1)
        
        self.fpga.progdev(firmware)
        #self.ifBoard.progAdcClock2(512e6)
        self.ifBoard.progAdcClock2(499.3e6)
        self.ifBoard.muxes(1,0,0,0,1)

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

    def prog_chan_center(self, channel, x0, y0):
        self.box.prog_chan_center(x0, y0, channel)

    def default_phasematrix(self):
        return default_phasematrix(self.dsp_name)

    def default_calib_filename(self):
        return default_calib_filename(self.dsp_name)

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
                0.0, 0.0,
                0.0, 0.0)

    def write_channel(self, ch_num, fmult, freq, amp, IQ_rat, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset):
        '''This always writes the DAC/DDC DDSs'''
        #print 'write_channel.128 parms', ch_num, freq, amp, up_iq_delta, up_phase_offset, down_iq_delta, down_phase_offset

        (f_dac, f_ddc_mix, _) = self.calculate_freqs(fmult, freq)
        #print 'tone', ch_num, f_dac, f_ddc_mix, amp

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

            print 'tone', k, ch_num[k], f_dac, f_ddc_mix, amp[k], up_phase_offset[k], up_iq_delta[k], down_phase_offset[k], down_iq_delta[k]
            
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
        print 'num clipped I %d (%f %%) ' % (I_clipped, 100.0 * I_clipped/len(I_dac))
        print 'num clipped Q %d (%f %%) ' % (Q_clipped, 100.0 * Q_clipped/len(Q_dac))
        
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

        print 'begin QDR0 write'
        self.write_int('dac_select_qdr_ndds', 1)  #Select the QDR as the DAC driver
        self.write_int('dac_qdr_enable', 0)  #Stop Reading to the QDR from the Firmware side
        self.fpga.write('qdr0_memory', lut_packed[:2**22], 0)
        self.fpga.write('qdr0_memory', lut_packed[2**22:], 2**22)
        self.write_int('dac_qdr_enable', 1)
        print 'end QDR0 write'


        lut_out0 = self.fpga.read('qdr0_memory', 2**22, 0)
        lut_out1 = self.fpga.read('qdr0_memory', 2**22, 2**22)

        print lut_out0 == lut_packed[:2**22], lut_out1 == lut_packed[2**22:]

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

        print 'begin QDR1 write'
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
        print 'end QDR1 write'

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
        max_ch =0
        for addr in xrange(128):
            self.write_int('bin_buffer_addr', addr)
            if self.read_int('bin_buffer_dout') & (1 << 9):
                max_ch = addr
        return max_ch
        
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

        #print bytes_per_sample, frameSize, sampPerChannel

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
        #print 'dsp.write_int', name, value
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
            print ["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--stdout"]
        p = subprocess.Popen(["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--stdout"], stdout=subprocess.PIPE)
        data = p.stdout.read()
        rd = r2.R2Data(content=data, fs=fs, fr=fr, log=log, twos=twos)
        return rd
    else:
        if log:
            print ["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--file", fsuffix]
        p = subprocess.Popen(["ruc", "8016", "%d" % npack, "--ip", dest_ip_str, "--port", "%d" % dest_port, "--file", fsuffix], stdout=subprocess.PIPE)
        fname = p.stdout.read()
        return fname.strip()
    
