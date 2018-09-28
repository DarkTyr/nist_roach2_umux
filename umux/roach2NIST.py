#!/bin/env ipython

'''

'''
import struct
import socket
import time #figure out how long it takes to write the LUT
import random #to generate random numbers for phase distribution in tones
import math
import numpy
from corr import katcp_wrapper 
from cmath import phase
fpga = katcp_wrapper.FpgaClient

class Roach2NIST:
    def __init__(self, fpga):
        self.fpga = fpga
        #DAC LUT variables
        self.sampleRate = 512e6
        self.dac_lut_offset = 0
        self.lutBuffer = 2**16
        self.offset = 0

    def dacFreqCombLUT(self, frequencies = [0.0], amplitude = [1.0], phase = [0.0]):
        dac_bit_range = 2**15 - 1 #15 bits plus the sign bit
        frequencyRes = self.sampleRate / self.lutBuffer
        size = int(self.sampleRate / frequencyRes)
        I, Q = numpy.array([0.0] * size), numpy.array([0.0] * size)
        single_I, single_Q = numpy.array([0.0] * size), numpy.array([0.0] * size)
        #generate table for each frequency and add to master table I and Q
        print len(frequencies), size, self.sampleRate, self.offset
        for n in range(len(frequencies)):
                x = [2 * math.pi * frequencies[n] * (t) / self.sampleRate + phase[n] for t in range(size)]
                y = [2 * math.pi * frequencies[n] * t / self.sampleRate + phase[n] for t in range(size)]
                single_I = amplitude[n] * math.cos(x)
                single_Q = amplitude[n] * math.sin(y)
                
                #Add current frequency LUT to the DAC LUT
                I = I + single_I
                Q = Q + single_Q
        #find absolute max value for each time step
        a = numpy.array([abs(I).max(), abs(Q).max()])
        
        #transform I and Q into maximum unity vectors
        self.dac_I = numpy.array([int(i * dac_bit_range / a.max()) for i in I])
        self.dac_Q = numpy.array([int(q * dac_bit_range / a.max()) for q in Q])

    def createLUTs(self):
        'createLUTs()'

        binaryData = ''
        padzero = struct.pack('>h', 0x0000)

        for n in range(len(self.dac_Q)/2):
            if(n < 10):
                print self.dac_I[2*n], self.dac_I[2*n+1]
                
            i_dac_0 = struct.pack('>h', self.dac_I[2*n])
            i_dac_1 = struct.pack('>h', self.dac_I[2*n+1])
            i_dac_2 = struct.pack('>h', self.dac_I[2*n])
            i_dac_3 = struct.pack('>h', self.dac_I[2*n+1])
            q_dac_0 = struct.pack('>h', self.dac_Q[2*n])
            q_dac_1 = struct.pack('>h', self.dac_Q[2*n+1])
            q_dac_2 = struct.pack('>h', self.dac_Q[2*n])
            q_dac_3 = struct.pack('>h', self.dac_Q[2*n+1])
            
            i_dds_0 = struct.pack('>h', 0x0000)
            i_dds_1 = struct.pack('>h', 0x0000)
            q_dds_0 = struct.pack('>h', 0x0000)
            q_dds_1 = struct.pack('>h', 0x0000)
            
            
            
            #binaryData = binaryData + q_dac_1 + q_dac_0 + i_dac_1 + i_dac_0 \
            #                       + q_dds_1 + q_dds_0 + i_dds_1 + i_dds_0
             
            binaryData = binaryData + i_dds_1 + i_dds_0 + i_dds_1 + i_dds_0 \
                                    + i_dds_1 + i_dds_0 + i_dds_1 + i_dds_0 \
                                    + q_dds_1 + q_dds_0 + i_dds_1 + i_dds_0 \
                                    + i_dds_1 + i_dds_0 + q_dac_1 + q_dac_0 \
                                    + i_dac_1 + i_dac_0 + padzero + padzero 
            #binaryData = binaryData + padding + i_dac_1 + i_dac_0
            if(n == 16):
                print list(binaryData)
                
        return binaryData
    
    def createLUTsCount(self, number):
        binaryData = ''
        for x in range(number):
            temp = struct.pack('>h', x)
            binaryData = binaryData + temp
        return binaryData
            
        

    def writeLUTs(self,binaryData):
        self.fpga.write_int('dacEn', 0)   
        self.fpga.write_int('dram_sm_cmd_port', 60002)
        self.fpga.write_int('dram_sm_size', len(binaryData)/40 - 1)
        self.fpga.write_int('dram_wr_select', 1)
        self.fpga.write_int('dram_sm_arm', 1)
        self.fpga.write_int('dram_sm_arm', 0)
        #self.uploadBinaryData(binaryData, 1024, '192.168.3.13', 60000)
        self.uploadBinaryData(binaryData, 1280, '192.168.3.13', 60000)
        self.fpga.write_int('dram_sm_arm', 0)
        self.fpga.write_int('dram_wr_select', 0)

    def uploadLUTs(self):
        binary_data = self.createLUTs()
        self.uploadBinaryData(binary_data)
        

    def uploadBinaryData(self, binary_data, packet_len = 1024, dest_ip = '192.168.3.13', dest_port = 60000):
        data_len = len(binary_data)
        npkt = data_len/packet_len

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(('', 60002)) #source socket, note: you can put an ip in the ''
        for x in xrange(npkt):
            sock.sendto(binary_data[x*packet_len:(x+1)*packet_len], (dest_ip, dest_port))
            time.sleep(0.100)

    def regWriteLUT(self):
        start_time = time.time()
        size = len(self.dac_I)
        self.fpga.write_int('lut_cmd_valid', 0)
        self.fpga.write_int('lut_rd_ack', 0)
        
        for x in range(size/2):
            self.fpga.write_int('lut_datain0', (self.dac_I[2 * x + 1] << 16) + (self.dac_I[2 * x] << 0))
            self.fpga.write_int('lut_datain1', (self.dac_Q[2 * x + 1] << 16) + (self.dac_Q[2 * x] << 0))
            self.fpga.write_int('lut_datain2', self.dac_Q[2 * x])
            self.fpga.write_int('lut_datain3', self.dac_Q[2 * x + 1])
            
            self.fpga.write_int('lut_Read_notWrite', 0)
            self.fpga.write_int('lut_address', x)
            self.fpga.write_int('lut_cmd_valid', 1)
            self.fpga.write_int('lut_cmd_valid', 0)
            self.fpga.write_int('lut_cmd_valid', 1)
            self.fpga.write_int('lut_cmd_valid', 0)

        stop_time = time.time()
        delta_time = (stop_time - start_time)/60.0
        print 'Reg banging the DRAM took: ' + repr(delta_time) + ' minutes'
            
    def regReadLUT(self, size, startAddr = 0):
        self.fpga.write_int('lut_cmd_valid', 0)
        self.fpga.write_int('lut_rd_ack', 0)
        array = []
        #I0 = []
        #Q0 = []
        #Idds = []
        #Qdds = []
        #sixtyfour = []
        
        reg0 = []
        reg1 = []
        reg2 = []
        reg3 = []
        reg4 = []
        reg5 = []
        reg6 = []
        reg7 = []
        reg8 = []
        addr = []

        for x in range(startAddr, startAddr + size, 1):
            self.fpga.write_int('lut_Read_notWrite', 1)
            self.fpga.write_int('lut_address', x)
            self.fpga.write_int('lut_cmd_valid', 1)
            self.fpga.write_int('lut_cmd_valid', 0)
            reg0.append(self.fpga.read_uint('lut_dataout0'))
            reg1.append(self.fpga.read_uint('lut_dataout1'))
            reg2.append(self.fpga.read_uint('lut_dataout2'))
            reg3.append(self.fpga.read_uint('lut_dataout3'))
            reg4.append(self.fpga.read_uint('lut_dataout4'))
            reg5.append(self.fpga.read_uint('lut_dataout5'))
            reg6.append(self.fpga.read_uint('lut_dataout6'))
            reg7.append(self.fpga.read_uint('lut_dataout7'))
            reg8.append(self.fpga.read_uint('lut_dataout8'))
            addr.append(x)
            #I0.append((reg0 >> 00) & 0xFFFF) 
            #I0.append((reg0 >> 16) & 0xFFFF) 
            #Q0.append((reg1 >> 00) & 0xFFFF) 
            #Q0.append((reg1 >> 16) & 0xFFFF)
            #Idds.append((reg2 >> 00) & 0xFFFF) 
            #Idds.append((reg2 >> 16) & 0xFFFF) 
            #Qdds.append((reg3 >> 00) & 0xFFFF) 
            #Qdds.append((reg3 >> 16) & 0xFFFF)
            
            self.fpga.write_int('lut_rd_ack', 1)
            self.fpga.write_int('lut_rd_ack', 0)
            #self.fpga.write_int('lut_rd_ack', 1)
            #self.fpga.write_int('lut_rd_ack', 0)
#       for x in range(len(I0)):
#           array.append([Q1[x], Q0[x], I1[x], I0[x]])
#       for x in range(len(I0)):
#           compArray.append([self.dac_Q[2 * x + 1], self.dac_Q[2 * x], self.dac_I[2 * x + 1], self.dac_I[2 * x]])
        return addr, reg8, reg7, reg6, reg5, reg4, reg3, reg2, reg1, reg0
    
    def shortTwosComp(self, data):
        array = numpy.empty(len(data))
        for x in range(len(data)):
            if(data[x] & 0x8000):
                array[x] = ((~data[x] + 1) & 0xFFFF) * (-1)
            else:             
                array[x] = ((data[x]) & 0xFFFF)
        return array
    
    def progFreqDDS1(self, freq, bitWidth, sampleFreq):
        phaseIncrement = (freq * 2**bitWidth / sampleFreq)
        self.fpga.write_int('dac1_dds_config_pinc', int(phaseIncrement))
        self.fpga.write_int('dac1_dds_config_poff', 0)
        self.fpga.write_int('dac1_dds_config_valid', 1)
        self.fpga.write_int('dac1_dds_config_valid', 0)
        
    def progFreqDDS2(self, freq, bitWidth, sampleFreq):
        phaseIncrement = (freq * 2**bitWidth / sampleFreq)
        self.fpga.write_int('dac2_dds_config_pinc', int(phaseIncrement))
        self.fpga.write_int('dac2_dds_config_poff', 0)
        self.fpga.write_int('dac2_dds_config_valid', 1)
        self.fpga.write_int('dac2_dds_config_valid', 0)
        
    def progDDS4Tone(self, freqArrayMHz, offsetArrayDeg, constantMult, ranPhase = True):
        if(numpy.size(freqArrayMHz) != 4):
            return 'The number of tones given must be 4'
        if(numpy.size(offsetArrayDeg) != 4):
            return 'The number of offsets given must be 4'
        if(numpy.size(constantMult) != 4):
            return 'The number of constants given must be 4'
            
        freq = numpy.array(freqArrayMHz)
        offset = numpy.array(offsetArrayDeg)
        k = numpy.array(constantMult)
        k *= (2 ** 15) - 1
        
        if(freq.max() > 128):
            return 'The maximum frequency is 128MHz'
        
        bitwidth = 24
        sampleFreq = 256
        
        pinc = (freq * 2**bitwidth / sampleFreq)
        poff = (offset * 2**bitwidth / 360)
        
        print pinc, poff
        if(ranPhase == True):
            phase = numpy.array([random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1))])
        else:
            phase = numpy.array([0, 0, 0, 0])
        
        print phase
        
        print phase - poff, phase + numpy.abs(poff)
        
        
        channel = 0
        self.fpga.write_int('dds_tone0_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k0', k[channel])       
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone0_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone0_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone0_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone0_poff1', int(phase[channel] + abs(poff[channel])))
            
        channel = 1
        self.fpga.write_int('dds_tone1_pinc',int(pinc[channel]))
        self.fpga.write_int('dds_k1', k[channel])       
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone1_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone1_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone1_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone1_poff1', int(phase[channel] + numpy.abs(poff[channel])))
            
        channel = 2
        self.fpga.write_int('dds_tone2_pinc',int(pinc[channel]))
        self.fpga.write_int('dds_k2', k[channel])       
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone2_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone2_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone2_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone2_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 3
        self.fpga.write_int('dds_tone3_pinc',int(pinc[channel]))
        self.fpga.write_int('dds_k3', k[channel])       
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone3_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone3_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone3_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone3_poff1', int(phase[channel] + numpy.abs(poff[channel])))
        
        self.fpga.write_int('dds_valid', 0)
        self.fpga.write_int('dds_valid', 1)
        self.fpga.write_int('dds_valid', 0)

    def progDDS8Tone(self, freqArrayMHz, offsetArrayDeg, constantMult, ranPhase = True):
        if(numpy.size(freqArrayMHz) != 8):
            return 'The number of tones given must be 4'
        if(numpy.size(offsetArrayDeg) != 8):
            return 'The number of offsets given must be 4'
        if(numpy.size(constantMult) != 8):
            return 'The number of constants given must be 4'

        freq = numpy.array(freqArrayMHz)
        offset = numpy.array(offsetArrayDeg)
        k = numpy.array(constantMult)
        k *= (2 ** 15) - 1

        if(freq.max() > 128):
            return 'The maximum frequency is 128MHz'

        bitwidth = 24
        samplefreq = 256

        pinc = (freq * 2**bitwidth / samplefreq)
        poff = (offset * 2**bitwidth / 360)

        print pinc, poff
        if(ranPhase == True):
            phase = numpy.array([random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1))])
        else:
            phase = numpy.array([0, 0, 0, 0, 0, 0, 0, 0])

        channel = 0
        self.fpga.write_int('dds_tone0_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k0', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone0_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone0_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone0_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone0_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 1
        self.fpga.write_int('dds_tone1_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k1', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone1_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone1_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone1_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone1_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 2
        self.fpga.write_int('dds_tone2_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k2', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone2_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone2_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone2_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone2_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 3
        self.fpga.write_int('dds_tone3_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k3', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone3_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone3_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone3_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone3_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 4
        self.fpga.write_int('dds_tone4_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k4', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone4_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone4_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone4_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone4_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        self.fpga.write_int('dds_valid', 0)
        self.fpga.write_int('dds_valid', 1)
        self.fpga.write_int('dds_valid', 0)

        channel = 5
        self.fpga.write_int('dds_tone5_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k5', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone5_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone5_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone5_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone5_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 6
        self.fpga.write_int('dds_tone6_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k6', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone6_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone6_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone6_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone6_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 7
        self.fpga.write_int('dds_tone7_pinc', int(pinc[channel]))
        self.fpga.write_int('dds_k7', k[channel])
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_tone7_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_tone7_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_tone7_poff', int(phase[channel]))
            self.fpga.write_int('dds_tone7_poff1', int(phase[channel] + numpy.abs(poff[channel])))


        self.fpga.write_int('dds_valid', 0)
        self.fpga.write_int('dds_valid', 1)
        self.fpga.write_int('dds_valid', 0)
        
    def progDataPacketizer(self, channel = 0):
        if(channel == 0): 
            '''4tone data R and I'''

            # # Following is for holmes firmware
            # packetType = 0x00
            # packetVersion = 0x00
            # numChannels = 0x0001
            # sampPerChannel = 1000
            # flags = 0x03 # 64-bit unsigned
            # frameSize = 1000
            # frameIncrement = sampPerChannel
            #
            # print 'Data packetizer has been configured for streaming channel 0 : 4 tone R and I data'

           # Following is for 4-tone
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0004
            sampPerChannel = 0x0FA
            flags = 0x16 # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 0 : 4 Tone Data R and I'
                       
        elif(channel == 1):
            '''64bit linear counter'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0001
            sampPerChannel = 1000/4
            flags = 0x16 # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel

            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0001
            sampPerChannel = 1000
            flags = 0x03 # 64-bit unsigned
            frameSize = 1000

            
            print 'Data packetizer has been configured for streaming channel 1 : 64 bit linear counter'
            
        elif(channel == 2):
            '''raw ADC I and Q data'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0002
            sampPerChannel = 0x07D0
            flags = 0x0005 # 16-bit signed
            frameSize = 1000
            frameIncrement = sampPerChannel
            
            print 'Data packetizer has been configured for streaming channel 2 : RAW ADC Data I and Q'
            
        else:
            print 'the only available channel options are 0, 1, 2: 4tone, 1tone, direct adc'
            return 

        packetFrameSettings = frameIncrement << 16 | frameSize << 0
    
        self.enableDataPacketizer(False)

        #Have to reset the fifo's and tengbe to eliminate random data and possible overrun conditions
        self.fpga.write_int('reset', 5)
        time.sleep(2)
        self.fpga.write_int('reset', 0)
        self.fpga.write_int('data_selector', channel)
        self.fpga.write_int('data_packetType', packetType)
        self.fpga.write_int('data_packetVersion', packetVersion)
        self.fpga.write_int('data_channelCount', numChannels)
        self.fpga.write_int('data_channelSamp', sampPerChannel)
        self.fpga.write_int('data_flags', flags)
        self.fpga.write_int('data_packetFrameSettings', packetFrameSettings)

        
    def enableDataPacketizer(self, state = True):
        self.fpga.write_int('data_enable', int(state))

    def prog8DataPacketizer(self, channel = 0):
        if(channel == 0):
            '''8tone data R and I'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0008
            sampPerChannel = 1000/numChannels
            flags = 0x16 # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 0 : 8 tone data R and I'

        elif(channel == 1):
            '''1tone data R and I after FIR'''

            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0001
            sampPerChannel = 1000
            flags = 0x16  # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 1 : 1 tone - data FIR'

        elif(channel == 2):
            '''1tone data R and I after circle centering'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0001
            sampPerChannel = 1000
            flags = 0x16  # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 2 : 1 tone - centered'

        elif(channel == 3):
            '''1tone data R and I after Arctan'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0001
            sampPerChannel = 0x07D0
            flags = 0x16  # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 3 : 1 tone - Arctan2'

        elif(channel == 4):
            '''raw ADC I and Q data'''
            packetType = 0x00
            packetVersion = 0x00
            flags = 0x0005  # 16-bit signed
            numChannels = 2
            frameSize = 1000
            sampPerChannel = 2000

            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 4 : Raw ADC - I and Q'

        else:
            print 'the only available channel options are 0, 1, 2, 3, 4: 8tone, 1tone-fir, 1tone-centered,' \
                  ' 1tone-ArcTan, direct adc'
            return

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
        if (channel == 0):
            self.fpga.write_int('reset', 0)
            self.enableDataPacketizer(True)
        else:
            self.enableDataPacketizer(True)
            self.fpga.write_int('reset', 0)

    def progFRDMDataPacketizer(self, channel = 0):
        if(channel == 0):
            '''4tone Flux Ramp Demod Output'''
            packetType = 0x00
            packetVersion = 0x01
            numChannels = 0x0004
            sampPerChannel = 2000/numChannels
            flags = 0x06 # 32-bit signed
            frameSize = 1000
            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 0 : 4tone Flux Ramp Demod Output'

        elif(channel == 1):
            '''8tone data R and I'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0004
            sampPerChannel = 1000/numChannels
            flags = 0x16 # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel
            print 'Data packetizer has been configured for streaming channel 1 : 4 Tone Accumulator Out'

        elif(channel == 2):
            '''1tone data R and I after FIR'''

            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0004
            sampPerChannel = 1000/numChannels
            flags = 0x16  # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 2 : 4 Tone FR LO mix'

        elif(channel == 3):
            '''4 tone data R and I after Arctan1'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0004
            sampPerChannel = 500
            flags = 0x06 # 32-bit signed
            frameSize = 1000
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 3 : 4 Tone Data R and I after Arctan1'

        elif(channel == 4):
            '''4 tone data R and I after DDC'''
            packetType = 0x00
            packetVersion = 0x00
            numChannels = 0x0004
            sampPerChannel = 250
            flags = 0x16 # 32-bit signed complex
            frameSize = 1000
            frameIncrement = sampPerChannel

            print 'Data packetizer has been configured for streaming channel 4 : 4 Tone Data R and I after DDC'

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

    def progBothDDS4Tone(self, freqArrayMHz, offsetArrayDeg, constantMult, ranPhase = True):

            self.progDDS4Tone(freqArrayMHz, offsetArrayDeg, constantMult, ranPhase)
            self.progFRDMDDS4Tone(freqArrayMHz, [180, 180, 180, 180], constantMult, ranPhase)


    def progFRDMDDS4Tone(self, freqArrayMHz, offsetArrayDeg, constantMult, ranPhase = True):
        if(numpy.size(freqArrayMHz) != 4):
            return 'The number of tones given must be 4'
        if(numpy.size(offsetArrayDeg) != 4):
            return 'The number of offsets given must be 4'
        if(numpy.size(constantMult) != 4):
            return 'The number of constants given must be 4'

        freq = numpy.array(freqArrayMHz)
        offset = numpy.array(offsetArrayDeg)
        k = numpy.array(constantMult)
        k *= (2 ** 15) - 1

        if(freq.max() > 128):
            return 'The maximum frequency is 128MHz'

        bitwidth = 24
        sampleFreq = 256

        pinc = (freq * 2**bitwidth / sampleFreq)
        poff = (offset * 2**bitwidth / 360)

        print pinc, poff
        if(ranPhase == True):
            phase = numpy.array([random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1)),
                           random.randrange(0, 2**(bitwidth-1))])
        else:
            phase = numpy.array([0, 0, 0, 0])

        print phase

        print phase - poff, phase + numpy.abs(poff)


        channel = 0
        self.fpga.write_int('dds_ddc_tone0_pinc', int(pinc[channel]))
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_ddc_tone0_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_ddc_tone0_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_ddc_tone0_poff', int(phase[channel]))
            self.fpga.write_int('dds_ddc_tone0_poff1', int(phase[channel] + abs(poff[channel])))

        channel = 1
        self.fpga.write_int('dds_ddc_tone1_pinc',int(pinc[channel]))
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_ddc_tone1_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_ddc_tone1_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_ddc_tone1_poff', int(phase[channel]))
            self.fpga.write_int('dds_ddc_tone1_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 2
        self.fpga.write_int('dds_ddc_tone2_pinc',int(pinc[channel]))
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_ddc_tone2_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_ddc_tone2_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_ddc_tone2_poff', int(phase[channel]))
            self.fpga.write_int('dds_ddc_tone2_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        channel = 3
        self.fpga.write_int('dds_ddc_tone3_pinc',int(pinc[channel]))
        if(poff[channel] >= 0):
            self.fpga.write_int('dds_ddc_tone3_poff', int(phase[channel] + poff[channel]))
            self.fpga.write_int('dds_ddc_tone3_poff1', int(phase[channel]))
        else:
            self.fpga.write_int('dds_ddc_tone3_poff', int(phase[channel]))
            self.fpga.write_int('dds_ddc_tone3_poff1', int(phase[channel] + numpy.abs(poff[channel])))

        self.fpga.write_int('dds_ddc_valid', 0)
        self.fpga.write_int('dds_ddc_valid', 1)
        self.fpga.write_int('dds_ddc_valid', 0)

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


