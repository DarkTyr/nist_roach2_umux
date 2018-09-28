#!/bin/env ipython

'''
TODO some description of the this module and what firmware it goes with.... Yeah right
'''

import time  # figure out how long it takes to write the LUT
import numpy as np
from corr import katcp_wrapper 

fpga = katcp_wrapper.FpgaClient


class Roach2NIST:

    def __init__(self, fpga):
        self.fpga = fpga
        # DDS variables, from firmware
        self._const_sampleRate = 256  # Msps
        self._const_dac_dds_bitwidth = 24


        self.channel_count = 32  # firmware dependent
        self.dest_ip = 192*(2**24) + 168*(2**16) + 3*(2**8) + 1
        self.dest_port = 60000
        #Port Configuration Information
        self.mac_base = (2 << 40) + (2 << 32)
        self.source_ip = 192*(2**24) + 168*(2**16) + 3*(2**8) + 13
        self.source_port = 60000

    def shortTwosComp(self, data):
        array = np.empty(len(data))
        for x in range(len(data)):
            if(data[x] & 0x8000):
                array[x] = ((~data[x] + 1) & 0xFFFF) * (-1)
            else:             
                array[x] = ((data[x]) & 0xFFFF)
        return array

    def prog_chan_power(self, mult, channel):
        k = int(((2 ** 15) - 1) * mult)
        str_reg_k = 'DDC_chan' + str(channel) + '_k'
        self.fpga.write_int(str_reg_k, k)

    def prog_chan_ddc(self, fres_mult, freq_Mhz, dac_theta_I, dac_theta_Q, ddc_theta_I, ddc_theta_Q, channel):

        if(freq_Mhz > 128):  # DDS nyquist frequency
            return 1
        #if(freq_Mhz < 0):
        #    return 1
        if(dac_theta_I > 360):
            return 1
        if(dac_theta_Q > 360):
            return 1
        if(ddc_theta_I > 360):
            return 1
        if(ddc_theta_Q > 360):
            return 1
        if(dac_theta_I < -360):
            return 1
        if(dac_theta_Q < -360):
            return 1
        if(ddc_theta_I < -360):
            return 1
        if(ddc_theta_Q < -360):
            return 1
        if(channel > (self.channel_count - 1)):  # zero indexed channel count
            return 1
        
        f_res = self._const_sampleRate*1e6/2**self._const_dac_dds_bitwidth*fres_mult
        f_dac = f_res*np.around(freq_Mhz*1e6/f_res)

        pinc = int(f_dac / (self._const_sampleRate*1e6) * 2**self._const_dac_dds_bitwidth)
        poff_dac_I = int(dac_theta_I * 2**self._const_dac_dds_bitwidth / 360)
        poff_dac_Q = int(dac_theta_Q * 2**self._const_dac_dds_bitwidth / 360)
        poff_ddc_I = int(ddc_theta_I * 2**self._const_dac_dds_bitwidth / 360)
        poff_ddc_Q = int(ddc_theta_Q * 2**self._const_dac_dds_bitwidth / 360)

        str_reg_pinc0 = 'DDC_chan' + str(channel) + '_pinc_dac'
        str_reg_pinc1 = 'DDC_chan' + str(channel) + '_dds_ddc_pinc'
        str_reg_dac_I = 'DDC_chan' + str(channel) + '_pof_dac_I'
        str_reg_dac_Q = 'DDC_chan' + str(channel) + '_pof_dac_Q'
        str_reg_ddc_I = 'DDC_chan' + str(channel) + '_pof_ddc_I'
        str_reg_ddc_Q = 'DDC_chan' + str(channel) + '_pof_ddc_Q'
        str_reg_valid = 'DDC_chan' + str(channel) + '_valid_ddc_dds'

        self.fpga.write_int(str_reg_pinc0, pinc)
        self.fpga.write_int(str_reg_pinc1, pinc)
        self.fpga.write_int(str_reg_dac_I, poff_dac_I)
        self.fpga.write_int(str_reg_dac_Q, poff_dac_Q)
        self.fpga.write_int(str_reg_ddc_I, poff_ddc_I)
        self.fpga.write_int(str_reg_ddc_Q, poff_ddc_Q)
        self.fpga.write_int(str_reg_valid, 0)
        self.fpga.write_int(str_reg_valid, 1)
        self.fpga.write_int(str_reg_valid, 0)

    def prog_dds(self):
        self.fpga.write_int('DDC_dac_dds_valid', 0)
        self.fpga.write_int('DDC_dac_dds_valid', 1)
        self.fpga.write_int('DDC_dac_dds_valid', 0)

    def enableDataPacketizer(self, state = True):
        self.fpga.write_int('data_enable', int(state))

    def prog_data_packetizer(self, channel = 0):
        if(channel == 0):
            '''Flux Ramp Demod Output'''
            maxNumSample = 2000  # 8000 bytes / 32 bits

            packetType = 0x00
            packetVersion = 0x01
            numChannels = self.channel_count
            sampPerChannel = int(maxNumSample/self.channel_count)
            flags = 0x0006 # 32-bit signed
            frameSize = sampPerChannel * self.channel_count / 2
            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 0 : Flux Ramp Demod Output'

        elif(channel == 1):
            '''Accumulator Out'''
            maxNumSample = 1000  # 8000 bytes / 64 bits

            packetType = 0x00
            packetVersion = 0x00
            numChannels = self.channel_count
            sampPerChannel = int(maxNumSample/self.channel_count)
            flags = 0x0016  # 32-bit signed complex
            frameSize = sampPerChannel * self.channel_count
            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 1 : Accumulator Out'

        elif(channel == 2):
            '''FR LO mix'''
            maxNumSample = 1000

            packetType = 0x00
            packetVersion = 0x00
            numChannels = self.channel_count
            sampPerChannel = int(maxNumSample/self.channel_count)
            flags = 0x0016  # 32-bit signed complex
            frameSize = sampPerChannel * self.channel_count
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 2 : FR LO mix'

        elif(channel == 3):
            '''Arctan0 Resonator Phase Angle'''
            maxNumSample = 2000

            packetType = 0x00
            packetVersion = 0x00
            numChannels = self.channel_count
            sampPerChannel = int(maxNumSample/self.channel_count)
            flags = 0x0006  # 32-bit signed
            frameSize = sampPerChannel * self.channel_count / 2
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 3 : Arctan0 Resonator Phase Angle'

        elif(channel == 4):
            '''4 tone data R and I after DDC'''
            maxNumSample = 1000

            packetType = 0x00
            packetVersion = 0x00
            numChannels = self.channel_count
            sampPerChannel = int(maxNumSample/self.channel_count)
            flags = 0x0016  # 32-bit signed complex
            frameSize = sampPerChannel * self.channel_count
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 4 : DDC Data I and Q'

        elif(channel == 5):
            '''raw ADC I and Q data'''
            packetType = 0x00
            packetVersion = 0x00
            flags = 0x0005  # 16-bit signed
            numChannels = 2
            frameSize = 1000
            sampPerChannel = 2000

            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 5 : Raw ADC - I and Q'

        else:
            print 'the only available channel options are 0, 1, 2, 3, 4, 5: 4tone FRDM out, 4tone ACC out, '\
                   '4tone FR Mix, 4tone Theta, 4tone DDC and center, direct adc'
            return

        print '    packetType: ' + str(packetType)
        print ' packetVersion: ' + str(packetVersion)
        print '         flags: ' + str(flags)
        print '   numChannels: ' + str(numChannels)
        print 'sampPerChannel: ' + str(sampPerChannel)
        print '     frameSize: ' + str(frameSize)
        print 'frameIncrement: ' + str(frameIncrement)

        packetFrameSettings = frameIncrement << 16 | frameSize << 0

        self.enableDataPacketizer(False)

        '''Have to reset the fifo's and tengbe to eliminate random data and possible overrun conditions'''
        self.fpga.write_int('reset', 5)
        time.sleep(2)
        self.fpga.write_int('data_selector', channel)
        self.fpga.write_int('data_packetType', packetType)
        self.fpga.write_int('data_packetVersion', packetVersion)
        self.fpga.write_int('data_channelCount', numChannels)
        self.fpga.write_int('data_channelSamp', sampPerChannel)
        self.fpga.write_int('data_flags', flags)
        self.fpga.write_int('data_packetFrameSettings', packetFrameSettings)
        if (channel == 5):
            self.enableDataPacketizer(True)
            self.fpga.write_int('reset', 0)

        else:
            self.fpga.write_int('reset', 0)
            self.enableDataPacketizer(True)

    def progFRMix(self, freqHz):
        if(freqHz > 128e6):
            return 'The maximum frequency is 128MHz'

        bitwidth = 32
        samplefreq = 256.0e6

        pinc = (freqHz * 2**bitwidth / samplefreq)

        self.fpga.write_int('fr_mix_pinc0', int(pinc))
        self.fpga.write_int('fr_mix_config_valid', 0)
        self.fpga.write_int('fr_mix_config_valid', 1)
        self.fpga.write_int('fr_mix_config_valid', 0)

    def enableCentering(self, state=True):
        if (state):
            self.fpga.write_int('center_translate_enable', 1)
            self.fpga.write_int('center_rotate_enable', 1)
        else:
            self.fpga.write_int('center_translate_enable', 0)
            self.fpga.write_int('center_rotate_enable', 0)

    def progFRMix(self, freqHz):
        if(freqHz > 128e6):
            return 'The maximum frequency is 128MHz'

        bitwidth = 32
        samplefreq = 256.0e6

        pinc = (freqHz * 2**bitwidth / samplefreq)

        self.fpga.write_int('fr_mix_pinc0', int(pinc))
        # self.fpga.write_int('fr_mix_config_valid', 0)
        # self.fpga.write_int('fr_mix_config_valid', 1)
        # self.fpga.write_int('fr_mix_config_valid', 0)

    def enableCentering(self, state=True):
        if (state):
            self.fpga.write_int('center_translate_enable', 1)
            self.fpga.write_int('center_rotate_enable', 1)
        else:
            self.fpga.write_int('center_translate_enable', 0)
            self.fpga.write_int('center_rotate_enable', 0)

    def prog_chan_center(self, x_not, y_not, channel):

        x0_fw = int(-x_not / 2.0**4)
        y0_fw = int(-y_not / 2.0**4)
        x0y0_packed = ((x0_fw & 0xFFFF) << 16) | (y0_fw & 0xFFFF)
        self.fpga.write_int('center_translate_din', x0y0_packed)
        self.fpga.write_int('center_translate_wr_addr', channel)
        self.fpga.write_int('center_translate_wr_en', 0)
        self.fpga.write_int('center_translate_wr_en', 1)
        self.fpga.write_int('center_translate_wr_en', 0)

        if (x_not == 0):
            x_rot = 0
        else:
            x_rot = int(-x_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        if (y_not == 0):
            y_rot = 0
        else:
            y_rot = int(y_not / np.sqrt(x_not**2 + y_not**2) * 2**14)

        xy_rot_packed = ((x_rot & 0xFFFF) << 16) | (y_rot & 0xFFFF)
        self.fpga.write_int('center_rotate_din', xy_rot_packed)
        self.fpga.write_int('center_rotate_wr_addr', channel)
        self.fpga.write_int('center_rotate_wr_en', 0)
        self.fpga.write_int('center_rotate_wr_en', 1)
        self.fpga.write_int('center_rotate_wr_en', 0)

    def prog_tengbe(self):
        self.fpga.tap_start('tap3', 'tengbe_gbe0', self.mac_base + self.source_ip, self.source_ip, self.source_port)
        self.fpga.write_int('tengbe_dest_ip', self.dest_ip)
        self.fpga.write_int('tengbe_dest_port', self.dest_port)
        time.sleep(7)  # sleep for a bit so it can build the routing table
