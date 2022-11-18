#!/usr/bin/env python

'''
TODO

* If starting up with ROACH2 turned off, give a useful message to user
* In general, handle errors from katcp gracefully
'''

import sys, string, time
from PyQt4 import QtGui
from PyQt4.QtGui import QApplication, QMainWindow, QMessageBox, QHeaderView, QFileDialog
from PyQt4.QtGui import QLabel, QDoubleSpinBox, QPlainTextEdit, QFont, QPushButton
from PyQt4.QtCore import QTimer, QThread, QObject, pyqtSignal, pyqtSlot, QAbstractTableModel
from PyQt4.QtCore import QDate, QTime, QDateTime, Qt
from r2g_ui import Ui_MainWindow

import numpy as np
from math import pi
import scipy.signal
import glob
import sip
import pickle

import roach2_data as r2
import phasematrix_fsw

import dsp_interface

# uncomment next two lines for better reporting of warnings
#import warnings
#warnings.simplefilter("error")

def bare_hex(n):
    h = hex(n)
    if h[0] == '-':
        h = h[1:]
    h = h[2:]
    if h[-1] == 'L':
        h = h[:-1]

    while len(h) < 8:
        h = '0' + h
    
    return h
    
def as_bold(s):
    return '<b>' + s + '</b>'

def as_bold_14pt(s):
    return '<span style="font-size:14pt">' + as_bold(s) + '</span>'

class R2BRAM(object):
    def __init__(self, name, value):
        self.addr = name
        self.value = value

class R2Register(object):
    def __init__(self, name, value):
        self.name = name
        self.value = value

    
class R2Gui(QMainWindow):

    def update_lo(self):
        if self.use_phasematrix:
            self.synth.setFrequencyGHz(self.ui.tb_lo.value()/1e3)
        else:
            print("Not setting LO, because communication to it isn't working")
    
    def read_lo_freq(self):
        if self.use_phasematrix:
            try:
                # Note that the phasematrix returns its frequency in mHz, not Hz!
                return self.synth.getFrequency()/1e9 #valon output in MHz, phasematrix in mHz
            except Exception as e:
                self.log_error(e)
                QMessageBox.warning(self, 'Exception Caught', 'Error calling phase matrix: %s' % e)
                return 0
        else:
            return self.ui.tb_lo.value()

    def init_phasematrix(self):
        self.ui.pb_update_lo.setEnabled(False)
        try:
            self.synth = phasematrix_fsw.PhaseMatrix_fsw(port = str(self.ui.cb_lo_port.currentText()))
            lo_freq = self.synth.getFrequency()/1e9 #valon output in MHz, phasematrix in mHz
            self.ui.tb_lo.setValue(lo_freq)
			#dBm modulator requires +4 (4+4+3=10)
            self.use_phasematrix = True
            self.ui.pb_update_lo.setEnabled(True)
        except Exception as e:
            self.use_phasematrix = False
            self.ui.pb_update_lo.setEnabled(False)
            self.log_error(e)

    def get_fw_type(self):
        return self.ui.cb_dsp_interface.currentIndex()

    def init_dsp(self):
        fw_type = self.get_fw_type()
        
        self.dsp = dsp_interface.get_dsp(self.dsp_name, fw_type)
        
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            self.ui.pb_reload_all.setEnabled(False)
            self.ui.pb_reload_bram.setEnabled(True)
            self.ui.tab_bram.setEnabled(True)
            self.ui.sb_dds_channel.setEnabled(True)
            self.ui.sb_streaming_channel.setEnabled(True)
            self.ui.rb_tones_dds.setEnabled(True)
            self.ui.rb_tones_qdr.setEnabled(True)
            self.ui.cb_bin_mix.setEnabled(True)
            self.ui.cb_bin_fir.setEnabled(True)
        elif fw_type in [dsp_interface.FW_32_CHAN, dsp_interface.FW_16_CHAN, dsp_interface.FW_AC_BIAS]:
            self.ui.rb_tones_dds.setChecked(True)
            self.ui.pb_reload_all.setEnabled(True)
            self.ui.pb_reload_bram.setEnabled(False)
            self.ui.tab_bram.setEnabled(False)
            self.ui.sb_dds_channel.setEnabled(False)
            self.ui.sb_streaming_channel.setEnabled(False)
            self.ui.rb_tones_dds.setEnabled(False)
            self.ui.rb_tones_qdr.setEnabled(False)
            self.ui.cb_bin_mix.setEnabled(False)
            self.ui.cb_bin_fir.setEnabled(False)
        elif fw_type in [dsp_interface.FW_16_CHAN_FULL, dsp_interface.FW_32_CHAN_FULL]:
            self.ui.rb_tones_dds.setChecked(True)
            self.ui.pb_reload_all.setEnabled(True)
            self.ui.pb_reload_bram.setEnabled(False)
            self.ui.tab_bram.setEnabled(False)
            self.ui.sb_dds_channel.setEnabled(False)
            self.ui.sb_streaming_channel.setEnabled(True)
            self.ui.rb_tones_dds.setEnabled(False)
            self.ui.rb_tones_qdr.setEnabled(False)
            self.ui.cb_bin_mix.setEnabled(False)
            self.ui.cb_bin_fir.setEnabled(False)
        else:
            raise Exception("Unknown DSP Interface")
        
        self.ui.cb_channels.setEnabled(True)
        self.ui.sb_fres_factor.setEnabled(True)
        self.ui.sb_fres_factor.setValue(0)

        self.init_gui_dsp_stuff()

    def init_gui_dsp_stuff(self):
        #
        # initialize tone widgets
        #
        # frequency resolution
        self.update_fres()
        

        # remove any existing widgets
        def remove_widget(l, k):
            # See http://stackoverflow.com/a/5942786/274967
            self.ui.sa_tones_widget.layout().removeWidget(l[0])
            sip.delete(l[0])
            l.remove(l[0])
            
        for k in xrange(len(self.tone_enable)):
            remove_widget(self.tone_enable, k)
            remove_widget(self.tone_up_freq, k)
            remove_widget(self.tone_up_phase, k)
            remove_widget(self.tone_down_phase, k)
            remove_widget(self.tone_amp, k)
            remove_widget(self.tone_iq_rat, k)
            remove_widget(self.tone_up_offset, k)
            remove_widget(self.tone_down_offset, k)
        
        # Now add new ones
        self.num_ch = self.dsp.read_number_of_channels()
        for k in xrange(self.num_ch):
            #self.ui.sa_tones_widget.layout().addWidget(QLabel("Ch %d" % k, self), k+1, 0)
            pb_enable = QPushButton("Ch %d" % k, self)
            pb_enable.setCheckable(True)
            pb_enable.setChecked(True)
            self.ui.sa_tones_widget.layout().addWidget(pb_enable, k+1, 0)
            self.tone_enable.append(pb_enable)

            def setup_double_spin_box(l, col, decimals, min, max, step, enabled):
                tmp_dsb = QDoubleSpinBox(self)
                tmp_dsb.setDecimals(decimals)
                tmp_dsb.setMinimum(min)
                tmp_dsb.setMaximum(max)
                tmp_dsb.setSingleStep(step)
                tmp_dsb.setEnabled(enabled)
                tmp_dsb.valueChanged.connect(self.tones_changed)

                self.ui.sa_tones_widget.layout().addWidget(tmp_dsb, k+1, col)
                l.append(tmp_dsb)

            setup_double_spin_box(self.tone_up_freq,     1, 3,    0.0, 10000.0, 0.01,      True)
            setup_double_spin_box(self.tone_up_phase,    2, 2, -360.0,   360.0, 0.01,       True)
            setup_double_spin_box(self.tone_down_phase,  3, 2, -360.0,   360.0, 0.01,       True)
            setup_double_spin_box(self.tone_amp,         4, 5,    0.0,     1.0, 0.001,     True)
            setup_double_spin_box(self.tone_iq_rat,      5, 6,    0.0,     2.0, 0.0001,  True)
            setup_double_spin_box(self.tone_up_offset,   6, 2, -360.0,   360.0, 0.1,       False)
            setup_double_spin_box(self.tone_down_offset, 7, 2, -360.0,   360.0, 0.1,       False)
        
        # Register Stuff
        self.reload_reg()
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            self.reload_bram()

        # LO
        phasematrix_name = self.dsp.default_phasematrix()
        self.ui.cb_lo_port.setCurrentIndex(self.ui.cb_lo_port.findText(phasematrix_name))

        # read current frequency and phase values from registers
        self.reload_tones()
        
        # data modes
        try:
            self.ui.cb_data_mode.currentIndexChanged.disconnect(self.dsp.write_data_mode)
        except TypeError as ex:
            # This indicates that signal/slot were not actually connected.
            # So safe to ignore.
            pass
        for k in xrange(self.ui.cb_data_mode.count()):
            self.ui.cb_data_mode.removeItem(0)
        for (mode, txt) in self.dsp.get_data_modes():
            self.ui.cb_data_mode.insertItem(mode, txt)
        self.ui.cb_data_mode.currentIndexChanged.connect(self.dsp.write_data_mode)
        
        for k in xrange(self.num_ch):
            self.ui.cb_plots_top_ch.addItem('%d' % k)
            self.ui.cb_plots_bot_ch.addItem('%d' % k)
        self.ui.cb_plots_top_ch.setCurrentIndex(0)
        self.ui.cb_plots_bot_ch.setCurrentIndex(1)

        try:
            if self.get_fw_type() in [dsp_interface.FW_128_CHAN, 
                                      dsp_interface.FW_16_CHAN_FULL, 
                                      dsp_interface.FW_32_CHAN_FULL, 
                                      dsp_interface.FW_32_PFB, 
                                      dsp_interface.FW_128_PFB]:
                self.ui.sb_streaming_channel.setValue(self.dsp.read_data_mode_channel())

            if self.get_fw_type() in [dsp_interface.FW_128_CHAN, 
                                      dsp_interface.FW_16_CHAN_FULL, 
                                      dsp_interface.FW_32_CHAN_FULL, 
                                      dsp_interface.FW_32_PFB, 
                                      dsp_interface.FW_128_PFB]:
                if self.dsp.read_int('dac_select_qdr_ndds') == 1:
                    self.ui.rb_tones_qdr.setChecked(True)
                else:
                    self.ui.rb_tones_qdr.setChecked(False)
                self.ui.cb_bin_mix.setChecked(self.dsp.read_int('bin_mix_enable'))
                self.ui.cb_bin_fir.setChecked(self.dsp.read_int('fine_fir_enable'))

        except:
            # assume that if an exception was raised, it is because the firmware loaded
            # does not support the mode4 channel stuff (i.e., it is wrong type of firmware
            # for this firmware type). This can happen when you swith to a new firmware type
            # prior to loading a new firmware type.
            pass

        try:
            self.ui.cb_channels.currentIndexChanged.disconnect(self.update_plots)
        except TypeError as ex:
            # This indicates that signal/slot were not actually connected.
            # So safe to ignore.
            pass
        for k in range(self.ui.cb_channels.count()):
            self.ui.cb_channels.removeItem(0)
        self.ui.cb_channels.addItem('All')
        for k in xrange(self.num_ch):
            self.ui.cb_channels.addItem('%d' % k)
        if self.get_fw_type() in [dsp_interface.FW_128_CHAN,
                                  dsp_interface.FW_16_CHAN_FULL,
                                  dsp_interface.FW_32_CHAN_FULL,
                                  dsp_interface.FW_32_PFB,
                                  dsp_interface.FW_128_PFB]:
            try:
                self.ui.cb_channels.setCurrentIndex(self.dsp.read_data_mode_channel()+1)
            except:
                pass # same as above
        else:
            self.ui.cb_channels.currentIndexChanged.connect(self.update_plots)
            
        self.calib_filename = self.dsp.default_calib_filename()
        if self.calib_filename != None:
            self.ui.l_calib_filename.setText(self.calib_filename)

        self.reload_firmware_values()

    def __init__(self, dsp_name):
        QMainWindow.__init__(self)

        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        self.ui.l_dsp_name.setText(string.upper(str(dsp_name)))
        
        # Widget lists to be used later
        self.tone_enable = []
        self.tone_up_freq = []
        self.tone_up_phase = []
        self.tone_down_phase = []
        self.tone_amp = []
        self.tone_iq_rat = []
        self.tone_up_offset = []
        self.tone_down_offset = []
        self.ui.actionQuit.triggered.connect(QtGui.qApp.quit)

        # DSP Interface
        self.dsp_name = dsp_name
        self.dsp = None
        fw_types = dsp_interface.FW_TYPES
        fw_descs = dsp_interface.FW_DESCS
        for k in xrange(len(fw_types)):
            self.ui.cb_dsp_interface.insertItem(fw_types[k], fw_descs[k])
        self.ui.cb_dsp_interface.currentIndexChanged.connect(self.init_dsp)
        
        # Phase Matrix Choice
        self.ui.cb_lo_port.insertItem(0, 'phasematrix1')
        self.ui.cb_lo_port.insertItem(1, 'phasematrix2')
        self.ui.cb_lo_port.setCurrentIndex(-1)
        self.ui.cb_lo_port.currentIndexChanged.connect(self.init_phasematrix)

        #
        # First setup GUI stuff that is independent of DSP interface
        #
        self.ui.pb_enable_all_channels.clicked.connect( lambda x: self.set_all_channels_enabled(True))
        self.ui.pb_disable_all_channels.clicked.connect(lambda x: self.set_all_channels_enabled(False))

        # tone loading/saving
        self.ui.pb_save_tones.clicked.connect(self.save_tones)
        self.ui.pb_load_tones.clicked.connect(self.load_tones)
        
        # Tone buttons
        self.ui.pb_reload_all.clicked.connect(self.reload_tones)
        self.ui.pb_update_lo.clicked.connect(self.update_lo)
        self.ui.pb_update_all.clicked.connect(self.update_all)
        self.ui.pb_zero_phi.clicked.connect(self.zero_phi)
        self.ui.pb_random_phi.clicked.connect(self.randomize_phi)

        # flux ramp stuff
        self.ui.sb_flux_ramp_freq.valueChanged.connect(lambda x: self.dsp.write_flux_ramp_freq(int(1e3*x)))
        
        # arc optimization
        self.ui.pb_optimize_arc.clicked.connect(self.optimize_arc)

        # calibration
        self.ui.pb_optimize_upmix.clicked.connect(self.optimize_upmix)
        self.ui.pb_calib_choose_file.clicked.connect(self.calib_choose_file)

        for k in xrange(3):
            self.ui.tv_reg.horizontalHeader().setResizeMode(k, QHeaderView.Stretch)

        self.ui.pb_reload_reg.clicked.connect(self.reload_reg)
        self.ui.pb_reload_bram.clicked.connect(self.reload_bram)
        
        self.ui.rb_centering_on.clicked.connect(lambda x: self.dsp.write_centering(1))
        self.ui.rb_centering_off.clicked.connect(lambda x: self.dsp.write_centering(0))

        self.ui.cb_auto_update.clicked.connect(lambda x: self.ui.pb_update_all.setEnabled(not x))

        self.ui.pb_set_centers1.clicked.connect(self.set_centers)
        self.ui.pb_set_centers2.clicked.connect(self.set_centers)

        # streaming channel number
        def streaming_channel_changed(ch):
            if self.get_fw_type() in [dsp_interface.FW_128_CHAN,
                                      dsp_interface.FW_16_CHAN_FULL,
                                      dsp_interface.FW_32_CHAN_FULL, 
                                      dsp_interface.FW_32_PFB,
                                      dsp_interface.FW_128_PFB]:
                self.dsp.write_data_mode_channel(ch)
                self.ui.cb_channels.setCurrentIndex(ch+1)
        self.ui.sb_streaming_channel.valueChanged.connect(streaming_channel_changed)

        def qdr_dds_changed():
            # Note that we need to appropriately update bram here too, or it will get
            # out of sync with the what the channelizer is actually doing.
            if self.get_fw_type() in [dsp_interface.FW_128_CHAN,
                                      dsp_interface.FW_32_PFB,
                                      dsp_interface.FW_128_PFB]:
                if self.ui.rb_tones_dds.isChecked():
                    self.dsp.write_int('dac_select_qdr_ndds', 0)
                    ch = self.ui.sb_dds_channel.value()
                    self.dsp.write_bram([ch], self.get_fmult(), [self.tone_up_freq[ch].value() - self.read_lo_freq()])
                else:
                    self.dsp.write_int('dac_select_qdr_ndds', 1)
                    ch_num = []
                    freq = []
                    for k in xrange(self.num_ch):
                        if self.tone_enable[k].isChecked():
                            ch_num.append(k)
                            freq.append(self.tone_up_freq[k].value() - self.read_lo_freq())
                    self.dsp.write_bram(ch_num, self.get_fmult(), freq)
        self.ui.rb_tones_dds.clicked.connect(qdr_dds_changed)
        self.ui.rb_tones_qdr.clicked.connect(qdr_dds_changed)
        
        self.ui.cb_bin_mix.clicked.connect(lambda x : self.dsp.write_int('bin_mix_enable', x))
        self.ui.cb_bin_fir.clicked.connect(lambda x : self.dsp.write_int('fine_fir_enable', x))

        #
        # Setup plots
        #
        self.ui.plot_arcs.addToolbar()
        self.ui.plot_arcs.clear()
        self.ui.plot_arcs.set_labels('Re{$S_{21}$}', 'Imag{$S_{21}$}', 'Raw Resonance Arcs')
        self.ui.plot_arcs.update()
        
        self.ui.plot_arcs_rot.addToolbar()
        self.ui.plot_arcs_rot.clear()
        self.ui.plot_arcs_rot.set_labels('Re{$S_{21}$}', 'Imag{$S_{21}$}', 'Rotated and Centered Arcs')
        self.ui.plot_arcs_rot.update()

        self.ui.plot_periods.addToolbar()
        self.ui.plot_periods.clear()
        self.ui.plot_periods.set_labels('xxx', 'yyy', 'zzz')
        self.ui.plot_periods.update()

        self.ui.plot_data1.addToolbar()
        self.ui.plot_data1.clear()
        self.ui.plot_data1.set_labels('xxx', 'yyy', 'zzz')
        self.ui.plot_data1.update()

        self.ui.plot_data2.addToolbar()
        self.ui.plot_data2.clear()
        self.ui.plot_data2.set_labels('xxx', 'yyy', 'zzz')
        self.ui.plot_data2.update()

        self.ui.plot_collisions.addToolbar()
        self.ui.plot_collisions.clear()
        self.ui.plot_collisions.set_labels('xxx', 'yyy', 'zzz')
        self.ui.plot_collisions.update()

        self.ui.plot_optimize.addToolbar()
        self.ui.plot_optimize.clear()
        self.ui.plot_optimize.set_labels('xxx', 'yyy', 'zzz')
        self.ui.plot_optimize.update()

        self.ui.plot_survey.addToolbar()
        self.ui.plot_survey.clear()
        self.ui.plot_survey.set_labels('Frequency (MHz)', '|S21|', 'Resonator Survey')
        self.ui.plot_survey.update()

        # Data Acquisition Page
        self.ui.pb_take_data.clicked.connect(self.take_data)

        # Collisions Page
        self.ui.pb_collisions_reload.clicked.connect(self.update_collisions)

        # Survey Page
        self.survey_fres = None
        self.ui.pb_load_survey.clicked.connect(self.load_survey)
        self.ui.pb_save_tones_survey.clicked.connect(self.save_tones_survey)
        self.ui.pb_take_survey.clicked.connect(self.take_survey)
        
        # Sync delay
        self.ui.cb_sync_delay.clicked.connect(lambda x : self.dsp.write_int('center_sync_extend_en', x))
        self.ui.sb_sync_delay.valueChanged.connect(lambda x: self.dsp.write_int('center_sync_delay', x))
        
        #
        # Firmware Programming
        #
        try:
            fpga = dsp_interface.get_fpga(self.dsp_name)
            bof_files = fpga.listbof()
            bof_files.sort()
            self.ui.cb_firmware.insertItems(0, bof_files)
            self.ui.pb_firmware_powerup.clicked.connect(self.power_up)
        except RuntimeError as e:
            self.log_error(e)
        self.ui.pb_demod_update.clicked.connect(self.update_demod)
        self.ui.pb_update_plots1.clicked.connect(self.update_plots)
        self.ui.pb_update_plots2.clicked.connect(self.update_plots)

        #
        # FFT Windows
        #
        self.ui.cb_fft_window.insertItem(0, 'hamming')
        self.ui.cb_fft_window.insertItem(0, 'blackmanharris')
        self.ui.cb_fft_window.insertItem(0, 'boxcar')
        
        #
        # If we can figure out what firmware is running, set the appropriate firmware
        #
        self.ui.cb_dsp_interface.setCurrentIndex(dsp_interface.read_firmware_type(dsp_name))

        # display frequency resolution
        self.ui.sb_fres_factor.valueChanged.connect(self.update_fres)
        
    def log_error(self, e):
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S %Z")
        txt = 'Caught Exception:\n%s' % str(e)
        for s in txt.splitlines():
            s = '%s: %s' % (timestamp, s) 
            print(s )
            self.ui.pte_log.appendPlainText('%s: %s' % (timestamp, s))

    def get_fmult(self):
        return 2**self.ui.sb_fres_factor.value()
    
    def get_fres(self):
        return self.dsp.get_base_fres()*self.get_fmult()
    
    def update_fres(self):
        self.ui.l_fres.setText("(%s Hz)" % str(self.get_fres()))
    
    def set_all_channels_enabled(self, enabled):
        for k in xrange(self.num_ch):
            self.tone_enable[k].setChecked(enabled)
    
    def power_up(self):
        self.dsp.power_up(self.ui.cb_firmware.currentText())
        self.reload_reg()
        self.reload_firmware_values()
        
    def zero_phi(self):
        for k in xrange(self.num_ch):
            self.tone_up_offset[k].setValue(0.0)
            
    def randomize_phi(self):
        for k in xrange(self.num_ch):
            deg = np.random.random()*360
            self.tone_up_offset[k].setValue(deg)
            
    def save_tones_survey(self):
        if self.survey_fres == None:
            QMessageBox.information(self, 'No Survey Loaded', 'You must load a survey before saving a tone file')
        else:
            filename = QFileDialog.getSaveFileName(self, "Tone File Name", "/data/umux/tones", "")
            if filename != "":
                # If we found more resonances than the firmware supports, just use the first num_ch of them.
                n_tones = min(len(self.survey_fres), self.num_ch)
                f_lo = self.ui.sb_survey_f_lo.value()
                r2.write_tune_file(filename, {
                    'tone.enable'      : np.concatenate((np.ones(n_tones), np.zeros(self.num_ch - n_tones))),
                    'tone.up_freq'     : np.concatenate((self.survey_fres[:n_tones], f_lo + np.zeros(self.num_ch - n_tones))),
                    'tone.up_phase'    : np.zeros(self.num_ch),
                    'tone.down_phase'  : np.zeros(self.num_ch),
                    'tone.amp'         : np.zeros(self.num_ch)+0.1,
                    'tone.iq_rat'      : np.ones(self.num_ch),
                    'tone.up_offset'   : np.random.random(self.num_ch)*360,
                    'tone.down_offset' : np.zeros(self.num_ch),
                    'tone.f_lo'        : f_lo,
                })
    
    def save_tones(self):
        filename = QFileDialog.getSaveFileName(self, "Tone File Name", "/data/umux/tones", "")
        if filename != "":
            r2.write_tune_file(filename, {
                'tone.enable'      : [int(pb.isChecked()) for pb in self.tone_enable],
                'tone.up_freq'     : [dsb.value() for dsb in self.tone_up_freq],
                'tone.up_phase'    : [dsb.value() for dsb in self.tone_up_phase],
                'tone.down_phase'  : [dsb.value() for dsb in self.tone_down_phase],
                'tone.amp'         : [dsb.value() for dsb in self.tone_amp],
                'tone.iq_rat'      : [dsb.value() for dsb in self.tone_iq_rat],
                'tone.up_offset'   : [dsb.value() for dsb in self.tone_up_offset],
                'tone.down_offset' : [dsb.value() for dsb in self.tone_down_offset],
                'tone.f_lo'        : self.ui.tb_lo.value(),
            })
        
    def load_tones(self):
        filename = QFileDialog.getOpenFileName(self, "Tone File Name", "/data/umux/tones", "")
        if filename != "":
            myvars = r2.read_tune_file(filename)
            for k in xrange(self.num_ch):
                self.tone_enable[k]     .setChecked(myvars['tone.enable'][k])
                self.tone_up_freq[k]    .setValue(myvars['tone.up_freq'    ][k])
                self.tone_up_phase[k]   .setValue(myvars['tone.up_phase'   ][k])
                self.tone_down_phase[k] .setValue(myvars['tone.down_phase' ][k])
                self.tone_amp[k]        .setValue(myvars['tone.amp'        ][k])
                if myvars.has_key('tone.iq_rat'):
                    self.tone_iq_rat[k] .setValue(myvars['tone.iq_rat'     ][k])
                else:
                    self.tone_iq_rat[k] .setValue(1.0)
                self.tone_up_offset[k]  .setValue(myvars['tone.up_offset'  ][k])
                self.tone_down_offset[k].setValue(myvars['tone.down_offset'][k])
                if myvars.has_key('tone.f_lo'):
                    self.ui.tb_lo.setValue(myvars['tone.f_lo'])
        
    def tones_changed(self, val):
        if self.ui.cb_auto_update.isChecked():
            self.update_all()
            
    def load_survey(self):
        survey_filename = str(QFileDialog.getOpenFileName(self, "Survey File Name", "/data/umux", ""))
        if survey_filename != "":
            self.load_survey_filename(survey_filename)

    def load_survey_filename(self, survey_filename):
        self.ui.l_survey_filename.setText(survey_filename)

        if (survey_filename.endswith('.pkl')):
            with open(survey_filename, 'rb') as f:
                data = pickle.load(f)
        else:
            data = np.loadtxt(survey_filename)

        f = data[:,0]
        S21 = data[:,1] + 1j*data[:,2]

        import guessResonanceFrequencies as grd
        (resind, self.survey_fres) = grd.guessResonanceFrequencies(f,S21, self.ui.sb_survey_bandwidth.value(), plot=False)

        # Estimated LO is 5 bandwidths above midpoint of largest gap, rounded to nearest MHz.
        gap_idx = np.argmax(np.diff(self.survey_fres))
        f_lo = 1.0*int((self.survey_fres[gap_idx] + self.survey_fres[gap_idx+1])/2 + 5*self.ui.sb_survey_bandwidth.value())
        self.ui.sb_survey_f_lo.setValue(f_lo)

        self.ui.plot_survey.clear()
        self.ui.plot_survey.figure.axes.plot(f, np.abs(S21))
        self.ui.plot_survey.figure.axes.plot(f[resind], np.abs(S21[resind]), 'og')
        self.ui.plot_survey.set_labels('Frequency (MHz)', '|S21|', 'Resonator Survey')
        self.ui.plot_survey.update()

        self.ui.l_survey_results.setText('Found %d resonances' % len(resind))

    def take_survey(self):
        filename = str(QFileDialog.getSaveFileName(self, "Survey File Name", "/data/umux", "(*.txt *.pkl)"))
        if filename != "":
            if filename.endswith(('.pkl', '.txt')):
                filename = filename[:-4]
            start_freq = self.ui.sb_survey_start_freq.value()
            stop_freq = self.ui.sb_survey_stop_freq.value()
            step_freq = self.ui.sb_survey_step_freq.value()
            pad = self.ui.sb_survey_pad.value()
            power = self.ui.sb_survey_power.value()
            naver = self.ui.sb_survey_naver.value()

            import alyE5071B
            vna = alyE5071B.alyE5071B(pad)
            #import alyRSzvc
            #vna = alyRSzvc.alyRSzvc(pad)
            #data = vna.measureSurvey(fi=start_freq,ff=stop_freq,fres=step_freq, power=power,mtype='S21',showplot=False,dataformat=0,savedata=False,filename=filename,ifbw=1000)
            data = vna.measureSurvey(fi=start_freq,ff=stop_freq,fres=step_freq, power=power, mtype='S21', displaytype='MLOG', averfact=naver, showplot=False, savedata=False, filename=filename)

            np.savetxt(filename + '.txt', data)

            self.load_survey_filename(filename + '.txt')


    def optimize_arc(self):
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            if self.ui.rb_tones_qdr.isChecked():
                self.dsp.write_int('dac_select_qdr_ndds', 0)
        self.ui.plot_optimize.clear()
                
        for k in xrange(self.num_ch):
            if self.tone_enable[k].isChecked():
                print('optimize_arc ch', k)

                # Now we are ready to optimize. This is the function that will
                # set the frequency and then measure the arc
                def func(freq):
                    self.ui.cb_channels.setCurrentIndex(k+1)
                    self.tone_up_freq[k].setValue(freq)
                    self.update_single_channel_dds(k)
                    self.dsp.reset_tones()
                    (_, _, noise_est) = self.update_plots()
                    self.ui.plot_optimize.figure.axes.plot(freq, noise_est, '+k')
                    print('optimize_arc func', ('%4.20f' % freq), 1./noise_est)
                    return noise_est


                '''
                start_freq = self.tone_up_freq[k].value()
                freqs = np.linspace(start_freq - 0.1, start_freq+0.1, 10)
                for fk in xrange(len(freqs)):
                    func(freqs[fk])
                self.tone_up_freq[k].setValue(start_freq)
                self.update_single_channel_dds(k)
                self.dsp.reset_tones()
                '''
                
                # now find a bracket prior to optimization
                start_freq = self.tone_up_freq[k].value()
                ans = scipy.optimize.bracket(func, start_freq, start_freq + 0.100, grow_limit=0.1)
                print('optimize_arc bracket', ans)
                (a,b,c) = (ans[0], ans[1], ans[2])
                ans = scipy.optimize.minimize_scalar(func, (a, b, c), method='Brent', tol=0.0000001)
                print('optimize_arc minimize_scalar', ans)
                #freq = ans.x
                #noise = ans.fun

        self.ui.plot_optimize.update()
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            if self.ui.rb_tones_qdr.isChecked():
                self.dsp.write_int('dac_select_qdr_ndds', 1)
        
     
    def calib_choose_file(self):
        self.calib_filename = str(QFileDialog.getOpenFileName(self, "Calibration File Name", "/data/umux/calib", ""))
        self.ui.l_calib_filename.setText(self.calib_filename)

    def optimize_upmix(self):
        import calibrate_iq
        if self.calib_filename == None:
            QMessageBox.critical(self, 'Calibration file has not been specified.', 'Calibration file has not been specified. Please go to the "IQ Calibration" tab and choose it')
            return

        (calib_offset, calib_amp, _, _) = calibrate_iq.load_calibration(self.calib_filename)
        for k in xrange(self.num_ch):
            f_lo = self.ui.tb_lo.value()/1e3
            if self.tone_enable[k].isChecked():
                f_rf = self.tone_up_freq[k].value()/1e3
                offset = calib_offset(f_lo, f_rf - f_lo)
                self.tone_up_phase[k].setValue(offset)
                (amp, _) = calib_amp(f_lo, f_rf - f_lo, self.ui.sb_calib_tone_power.value())
                if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
                    self.tone_amp[k].setValue(amp)
                else:
                    self.tone_amp[k].setValue(amp*8.0)
                print('optimize_up_delta calib', offset, amp, f_lo, f_rf)
        self.update_all()
        print('done')

    def update_single_channel_dds(self, ch):
        f_lo = self.ui.tb_lo.value()
        freq = self.tone_up_freq[ch].value() - f_lo
        if self.tone_enable[ch].isChecked():
            amp = self.tone_amp[ch].value()
        else:
            amp = 0.0
        iq_rat = self.tone_iq_rat[ch].value()
        up_phase = self.tone_up_phase[ch].value()
        down_phase = self.tone_down_phase[ch].value()
        up_offset = self.tone_up_offset[ch].value()
        down_offset = self.tone_down_offset[ch].value()
        #print('update_single_channel_dds', freq, amp, up_phase, up_offset, down_phase, down_offset)
        self.dsp.write_channel(ch, self.get_fmult(), freq, amp, iq_rat, up_phase, up_offset, down_phase, down_offset)
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            self.dsp.write_int('bin_mix_select_qdr_ndds', 0)
            self.ui.sb_streaming_channel.setValue(ch)

    def update_all(self):
        self.update_lo()
        f_lo = self.read_lo_freq()
        
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            if self.ui.rb_tones_qdr.isChecked():
                # build arrays of tone information
                ch_num = []
                freq = []
                amp = []
                iq_rat = []
                up_phase = []
                up_offset = []
                down_phase = []
                down_offset = []
                for k in xrange(self.num_ch):
                    if self.tone_enable[k].isChecked():
                        ch_num.append(k)
                        freq.append(self.tone_up_freq[k].value() - f_lo)
                        amp.append(self.tone_amp[k].value())
                        iq_rat.append(self.tone_iq_rat[k].value())
                        up_phase.append(self.tone_up_phase[k].value())
                        up_offset.append(self.tone_up_offset[k].value())
                        down_phase.append(self.tone_down_phase[k].value())
                        down_offset.append(self.tone_down_offset[k].value())
                self.dsp.write_all_channels(ch_num, self.get_fmult(), freq, amp, iq_rat, up_phase, up_offset, down_phase, down_offset)
                self.ui.cb_bin_mix.setChecked(self.dsp.read_int('bin_mix_enable'))
                self.ui.cb_bin_fir.setChecked(self.dsp.read_int('fine_fir_enable'))

            else:
                ch = self.ui.sb_dds_channel.value()
                self.update_single_channel_dds(ch)
                if self.ui.cb_update_plots.isChecked():
                    self.update_plots()
                
        else:
            for ch in xrange(self.num_ch):
                self.update_single_channel_dds(ch)
        
            self.dsp.reset_tones()
        
            if self.ui.cb_update_plots.isChecked():
                self.update_plots()

            self.update_collisions()
        
    def update_collisions(self):
        self.ui.pte_collisions.clear()
        self.ui.pte_collisions.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.ui.pte_collisions.setFont(QFont("Courier", 9))
        self.ui.plot_collisions.clear()
        
        lo_freq = self.read_lo_freq()
        self.ui.plot_collisions.figure.axes.plot([lo_freq, lo_freq], [0,1], '--k')
        fcut = self.ui.dsb_collision_fcut.value()
        for k in xrange(self.num_ch):
            if (not self.ui.cb_collisions_active_only.isChecked()) or (self.tone_enable[k].isChecked()):

                # The Generated Tones
                freq = self.tone_up_freq[k].value()
                freq_bb = freq - lo_freq
                self.ui.plot_collisions.figure.axes.plot([freq, freq], [0,1], '-k')
                text = 'Ch%02d %8.3f (%8.3f): ' % (k, freq, freq_bb)

                # Collisions with direct and image tones
                for m in xrange(self.num_ch):
                    if ((not self.ui.cb_collisions_active_only.isChecked()) or (self.tone_enable[k].isChecked())) and self.tone_up_freq[m].value() != freq:
                        freq_bb_m = self.tone_up_freq[m].value() - lo_freq
                        self.ui.plot_collisions.figure.axes.plot([lo_freq - freq_bb_m, lo_freq - freq_bb_m],
                                                                 [0.75,1.75], '-b')
                        if abs(freq_bb_m - freq_bb) < fcut:
                            text = text + 'D Ch%02d df = %6.3f ' % (m, freq_bb_m - freq_bb)
                        if abs(freq_bb_m + freq_bb) < fcut:
                            text = text + 'I Ch%02d df = %6.3f ' % (m, freq_bb_m + freq_bb)

                # Collisions with third-order intermodulation products.
                #
                # What are the relevant products to look at? We have all products of form
                #
                # + f1 + f2 + f3 - out of band
                # + f1 + f2 - f3 - in-band
                # + f1 - f2 + f3 - in-band
                # - f1 + f2 + f3 - in-band
                # + f1 - f2 - f3 - in-band
                # - f1 + f2 - f3 - in-band
                # - f1 - f2 + f3 - in-band
                # - f1 - f2 - f3 - out of band
                # 
                # First the terms where a frequency appears twice, i.e. of the form
                #
                # 2f1 - f2 
                #
                # Naive approach is O(n^2) for each channel (so O(n^3) overall)
                if self.ui.cb_collisions_third.isChecked():
                    for m1 in xrange(self.num_ch):
                        if (not self.ui.cb_collisions_active_only.isChecked()) or (self.tone_enable[m1].isChecked()):
                            for m2 in xrange(self.num_ch):
                                if m1 == m2:
                                    continue
                                if (not self.ui.cb_collisions_active_only.isChecked()) or (self.tone_enable[m2].isChecked()):
                                    f1 = self.tone_up_freq[m1].value()
                                    f2 = self.tone_up_freq[m2].value()
                                    f_im = 2*f1 - f2
                                    if abs(freq - f_im) < fcut:
                                        self.ui.plot_collisions.figure.axes.plot([f_im, f_im], [-0.75,0.25], '-g')
                                        text = text + '3 Ch%02d-Ch%02d df = %6.3f ' % (m1, m2, freq - f_im)
                                
                self.ui.pte_collisions.appendPlainText(text)
                
        self.ui.plot_collisions.figure.axes.set_ylim([-0.85,1.85])
        self.ui.plot_collisions.set_labels('Frequency (MHz)', '', 'Tone Summary')
        self.ui.plot_collisions.update() 

    def add_v_phi(self, ang=None, sync=None):
        if ang != None:
            lag = self.ui.sb_periods_lag.value()
            line, = self.ui.plot_periods.figure.axes.plot(ang)
            color = line.get_color()
            self.ui.plot_periods.figure.axes.plot(np.arange(0,len(ang)-lag), ang[lag:], '--', color=color)
            self.ui.plot_periods.set_labels('Sample Number', 'Arc Angle (rad)', 'Flux Ramp Response')

        if sync != None:
            (a,b) = self.ui.plot_periods.figure.axes.get_ylim()
            self.ui.plot_periods.figure.axes.plot(a + sync*1.1*(b-a), color='k')

        self.ui.plot_periods.update()
        
    def add_resonance_arc(self, data, x0, y0, rr):
        data_rot = data * (-x0 + 1j*y0) + x0**2 + y0**2

        if self.ui.cb_channels.currentIndex() != 0:
            angs = (np.angle(data_rot))
            ang_range = (np.amax(angs) - np.amin(angs))*180/pi
            noise_est = 1./rr
            self.ui.l_fit_radius.setText('%.4g' % rr)
            self.ui.l_arc_angle.setText('%.4g' % ang_range)
            self.ui.l_sn_est.setText('%.4g' % (rr*ang_range))

            # warning: this is a hack. There's no reason in principle that we
            # can't print this information for other types of firmware, but in
            # practice I haven't yet gotten this working.
            if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
                print('channel %02d arc radius %f angle %f' % (self.dsp.read_data_mode_channel(), rr, ang_range))
        else:
            self.ui.l_fit_radius.setText('N/A')
            self.ui.l_arc_angle.setText('N/A')
            self.ui.l_sn_est.setText('N/A')
            noise_est = None
         
        aa = np.arange(0,2*np.pi,0.001)
        xvals = x0 + rr * np.cos(aa)
        yvals = y0 + rr * np.sin(aa)
        line, = self.ui.plot_arcs.figure.axes.plot(np.real(data), np.imag(data))
        color = line.get_color()
        self.ui.plot_arcs.figure.axes.plot(xvals, yvals, '--', color=color)
        self.ui.plot_arcs_rot.figure.axes.plot(np.real(data_rot), np.imag(data_rot), color=color)
        #self.ui.plot_arcs_rot.figure.axes.plot(angs*180/pi, color=color)
        #self.ui.plot_arcs_rot.figure.axes.plot(np.unwrap(angs)*180/pi, '--', color=color)
        self.ui.plot_arcs.set_labels('Re{$S_{21}$}', 'Imag{$S_{21}$}', 'Raw Resonance Arcs')
        self.ui.plot_arcs_rot.set_labels('Re{$S_{21}$}', 'Imag{$S_{21}$}', 'Rotated and Centered Arcs')
        self.ui.plot_arcs.axes_equal()
        self.ui.plot_arcs_rot.axes_equal()
        self.ui.plot_arcs.update()
        self.ui.plot_arcs_rot.update()

        return noise_est

    def update_plots(self):
        return self.update_plots_with_clear(True)
        
    def update_plots_with_clear(self, clear):
        noise_est = None

        # Only make plots in mode 4 and 3
        data_mode = self.dsp.read_data_mode()
        if data_mode != 4 and data_mode != 3:
            return

        # If we were called with clear=True under the 128-channel firmware, 
        # it is possible that the user has selected a "mode 4" channel that
        # isn't being streamed. This will lead to the program hanging. Check
        # for that condition, and alert the user.
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
            if self.ui.rb_tones_dds.isChecked():
                if self.ui.sb_streaming_channel.value() != self.ui.sb_dds_channel.value():
                    QMessageBox.warning(self, 'Bad Mode 4 Channel', 'The "Mode 4 Channel" is currently set to a different value than the DDS channel. No data will be plotted.')
                    return
            else:
                if not self.tone_enable[self.ui.sb_streaming_channel.value()].isChecked():
                    QMessageBox.warning(self, 'Bad Mode 4 Channel', 'The "Mode 4 Channel" is currently set to a channel that is not enabled. No data will be plotted.')
                    return
        
        if self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB]:
            fs = 2e6
        elif self.get_fw_type() == dsp_interface.FW_32_PFB:
            fs = 8e6
        elif self.get_fw_type() == dsp_interface.FW_32_CHAN:
            fs = 4e6
        elif self.get_fw_type() == dsp_interface.FW_16_CHAN:
            fs = 8e6
        elif self.get_fw_type() in [dsp_interface.FW_16_CHAN_FULL, dsp_interface.FW_32_CHAN_FULL]:
            fs = 16e6
        elif self.get_fw_type() == dsp_interface.FW_AC_BIAS:
            if data_mode == 3:
                fs = 256e6
            else:
                fs = 128e6
        else:
            raise Exception('Need to add fs values for this firmware type!')

        #
        # Acquire the data
        # 
        
        num_fr = self.ui.sb_num_fr.value()
        flux_ramp_freq = 1e3*self.ui.sb_flux_ramp_freq.value()
        if flux_ramp_freq == 0:
            QMessageBox.warning(self, 'Flux ramp set to 0', 'Flux ramp is set to zero. Please set the correct value on the "Firmware Programming" tab.')
            return
        samp_per_packet = self.dsp.read_int('data_channelSamp')
        num_samp = num_fr/flux_ramp_freq*fs
        npack = int(np.ceil(1.0 * num_samp / samp_per_packet))

        rd = self.dsp.take_data(npack, flux_ramp_freq, fs)

        (r,s,ss) = rd.coadd_by_ramp()
        deltas = np.array(np.nonzero((rd.sync[1:] - rd.sync[:-1]) == -1))
        if deltas.size == 0:
            QMessageBox.warning(self, 'Missing Sync Bit', 'Sync bit value are all the same. Is the sync connected to the ROACH2?')
            return
        ramp_start = deltas[0][0] / rd.n_chan + 1
        r = np.roll(r, r.shape[0] - ramp_start, axis=0)
        sr = np.roll(ss, ss.shape[0] - ramp_start, axis=0)

        #
        # extract arc centers and radii, but only in mode 4
        #
        if data_mode == 4:
            r_rot = np.zeros_like(r)
            x0 = np.zeros(rd.n_chan)
            y0 = np.zeros(rd.n_chan)
            rr = np.zeros(rd.n_chan)
            for k in xrange(rd.n_chan):
                if self.ui.rb_circle_taubin.isChecked():
                    method = 'taubin'
                else:
                    method = 'kasa'
                (x0[k], y0[k], rr[k], _, _) = r2.fit_circle(np.real(r[:,k]), np.imag(r[:,k]), method)
                r_rot[:,k] = r[:,k] * (-x0[k] + 1j*y0[k]) + x0[k]**2 + y0[k]**2
        else:
            x0 = None
            y0 = None
        
        #
        # Now plot the arcs, but only in mode 4
        #

        if clear:
            self.ui.plot_arcs.clear()
            self.ui.plot_arcs_rot.clear()
        if data_mode == 4:
            for k in xrange(rd.n_chan):
                if(self.get_fw_type() in [dsp_interface.FW_128_CHAN,
                                          dsp_interface.FW_16_CHAN_FULL,
                                          dsp_interface.FW_32_CHAN_FULL,
                                          dsp_interface.FW_32_PFB,
                                          dsp_interface.FW_128_PFB] or
                   self.ui.cb_channels.currentIndex() == 0 or
                   self.ui.cb_channels.currentIndex() == (k+1)):
                   noise_est = self.add_resonance_arc(r[:,k], x0[k], y0[k], rr[k])

        #
        # Now plot the V-Phi curves
        # 
        
        if clear:
            self.ui.plot_periods.clear()
        if (data_mode == 3) or (data_mode == 4 and self.ui.rb_centering_on.isChecked()):
            if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
                for k in xrange(rd.n_chan):
                    if data_mode == 4:
                        ang = np.angle(r[:,k])
                    else:
                        ang = np.unwrap(pi*r[:,k]/2.0**13)
                    self.add_v_phi(ang=ang)
            elif self.get_fw_type() in [dsp_interface.FW_16_CHAN_FULL, dsp_interface.FW_32_CHAN_FULL]:
                if data_mode == 4:
                    ang = np.angle(r[:,0])
                else:   
                    ang = np.unwrap(pi*r[:,0]/2.0**13)
                self.add_v_phi(ang=ang)
            else:
                for k in xrange(rd.n_chan):
                    if self.tone_enable[k].isChecked():
                        if data_mode == 4:
                            ang = np.angle(r[:,k])
                        else:
                            ang = np.unwrap(pi*r[:,k]/2.0**29)
                        self.add_v_phi(ang=ang)
            self.add_v_phi(sync=sr)

        #
        # All done!
        # 

        return x0, y0, noise_est
    
    def set_centers(self):
        if self.dsp.read_data_mode() == 4:
            if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB, dsp_interface.FW_32_PFB]):
                if self.ui.rb_tones_dds.isChecked():
                    (x0, y0, _) = self.update_plots()
                    k = self.dsp.read_data_mode_channel()
                    print('programming arc center ch', k)
                    self.dsp.prog_chan_center(k, x0[0], y0[0])
                else:
                    # QDR case
                    old_dm4_channel = self.dsp.read_data_mode_channel()
                    clear = True
                    for k in xrange(self.num_ch):
                        if self.tone_enable[k].isChecked() > 0:
                            self.dsp.write_data_mode_channel(k)
                            (x0, y0, _) = self.update_plots_with_clear(clear)
                            clear=False
                            print('programming arc center ch', k)
                            self.dsp.prog_chan_center(k, x0[0], y0[0])
                    self.dsp.write_data_mode_channel(old_dm4_channel)
            elif self.get_fw_type() in [dsp_interface.FW_16_CHAN_FULL, dsp_interface.FW_32_CHAN_FULL]:
                old_dm4_channel = self.dsp.read_data_mode_channel()
                clear = True
                for k in xrange(self.num_ch):
                    if self.tone_enable[k].isChecked() > 0:
                        self.dsp.write_data_mode_channel(k)
                        (x0, y0, _) = self.update_plots_with_clear(clear)
                        clear=False
                        print('programming arc center ch', k)
                        self.dsp.prog_chan_center(k, x0[0], y0[0])
                self.dsp.write_data_mode_channel(old_dm4_channel)
            else:
                (x0, y0, _) = self.update_plots()
                for k in xrange(self.num_ch):
                    if (not self.ui.cb_centering_active_only.isChecked() or
                        (self.ui.cb_centering_active_only.isChecked() and self.tone_enable[k].isChecked() > 0)):
                        print('programming arc center ch', k)
                        self.dsp.prog_chan_center(k, x0[k], y0[k])
        else:
            raise Exception("Can't set centers when not in mode 4")

    def reload_tones(self):
        try:
            lo_freq = self.read_lo_freq()

            self.ui.tb_lo.setValue(lo_freq)

            for k in xrange(self.num_ch):
                (freq, freq_down, amp, IQ_ratio, up_phase, up_offset, down_phase, down_offset) = self.dsp.read_channel(k)
                #print('ch', k, freq, freq_down)
                self.tone_up_freq[k].setValue(lo_freq - freq)
                self.tone_up_phase[k].setValue(up_phase)
                self.tone_down_phase[k].setValue(down_phase)
                self.tone_up_offset[k].setValue(up_offset)
                self.tone_down_offset[k].setValue(down_offset)
                if self.tone_enable[k].isChecked():
                    self.tone_amp[k].setValue(amp)
                    self.tone_iq_rat[k].setValue(IQ_ratio)
                    
        except RuntimeError as e:
            self.log_error(e)

    def reload_reg(self):
        try:
            dev_names = self.dsp.list_registers()
            
            self.reg_list = []
            for name in dev_names:
                value = self.dsp.read_int(name)
                self.reg_list.append(R2Register(name, value))
                
            self.ui.tv_reg.setModel(RegisterTableModel(self))
        except RuntimeError as e:
            self.log_error(e)

    def reload_bram(self):
        try:
            self.bram_list = []
            bram = self.dsp.read_bram()
            for k in xrange(len(bram)):
                self.bram_list.append(R2BRAM(k, bram[k]))
            self.ui.tv_bram.setModel(BRAMTableModel(self))
        except RuntimeError as e:
            self.log_error(e)

    def reload_firmware_values(self):
        try:
            self.ui.cb_data_mode.blockSignals(True)
            self.ui.cb_data_mode.setCurrentIndex(self.dsp.read_data_mode())
            self.ui.cb_data_mode.blockSignals(False)
            if self.get_fw_type() in [dsp_interface.FW_128_CHAN,
                                      dsp_interface.FW_16_CHAN_FULL,
                                      dsp_interface.FW_32_CHAN_FULL,
                                      dsp_interface.FW_32_PFB,
                                      dsp_interface.FW_128_PFB]:
                self.ui.sb_streaming_channel.blockSignals(True)
                self.ui.sb_streaming_channel.setMaximum(self.dsp.read_number_of_channels()-1)
                self.ui.sb_streaming_channel.setValue(self.dsp.read_data_mode_channel())
                self.ui.sb_streaming_channel.blockSignals(False)
                self.ui.cb_channels.setCurrentIndex(self.dsp.read_data_mode_channel()+1)
            
            centering_enabled = self.dsp.read_centering()

            if centering_enabled:
                self.ui.rb_centering_on.setChecked(True)
            else:
                self.ui.rb_centering_off.setChecked(True)

            (blank_start, blank_stop, mix_freq) = self.dsp.read_demodulation()
            self.ui.sb_demod_blank_start.setValue(blank_start)
            self.ui.sb_demod_blank_stop.setValue(blank_stop)
            self.ui.sb_demod_mix_freq.setValue(mix_freq)
            self.ui.sb_flux_ramp_freq.setValue(self.dsp.read_flux_ramp_freq()/1e3)

            self.ui.sb_sync_delay.setValue(self.dsp.read_int('center_sync_delay'))
            self.ui.cb_sync_delay.setChecked(self.dsp.read_int('center_sync_extend_en'))

        except RuntimeError as e:
            self.log_error(e)

    def update_demod(self):
        self.dsp.write_demodulation(
                               self.ui.sb_demod_blank_start.value(),
                               self.ui.sb_demod_blank_stop.value(),
                               self.ui.sb_demod_mix_freq.value())

    def take_data(self):
        # What to do depends on data mode
        data_mode = self.dsp.read_data_mode()
        if(self.get_fw_type() in [dsp_interface.FW_128_CHAN, dsp_interface.FW_128_PFB]):
            if data_mode == 0: # FRDM
                fs = 2e6 # not quite right?
                frdm_bits = 13
            elif data_mode == 1: # accum
                fs = 2e6
            elif data_mode == 2: # after PFB
                fs = 2e6
            elif data_mode == 3: # after arctan1
                fs = 2e6
            elif data_mode == 4: # after bin mix
                fs = 2e6
            elif data_mode == 5: # co-added ADC
                fs = 256e6
            else:
                raise Exception('Unknown data mode: %d' % data_mode)
        elif self.get_fw_type() == dsp_interface.FW_32_PFB:
            if data_mode == 0: # FRDM
                fs = 4e6 # not quite right?
                frdm_bits = 13
            elif data_mode == 1: # accum
                fs = 4e6
            elif data_mode == 2: # after PFB
                fs = 8e6
            elif data_mode == 3: # after arctan1
                fs = 8e6
            elif data_mode == 4: # after bin mix
                fs = 8e6
            elif data_mode == 5: # co-added ADC
                fs = 256e6
            else:
                raise Exception('Unknown data mode: %d' % data_mode)
        elif self.get_fw_type() == dsp_interface.FW_32_CHAN:
            if data_mode == 0: # FRDM
                fs = 4e6
                frdm_bits = 29
            elif data_mode == 1: # accum
                fs = 4e6
            elif data_mode == 2: # ???
                fs = 4e6
            elif data_mode == 3: # after arctan1
                fs = 4e6
            elif data_mode == 4: # after DDC
                fs = 4e6
            elif data_mode == 5: # co-added ADC
                fs = 256e6
            else:
                raise Exception('Unknown data mode: %d' % data_mode)
        elif self.get_fw_type() == dsp_interface.FW_16_CHAN:
            if data_mode == 0: # FRDM
                fs = 8e6
                frdm_bits = 29
            elif data_mode == 1: # accum
                fs = 8e6
            elif data_mode == 2: # ???
                fs = 8e6
            elif data_mode == 3: # after arctan1
                fs = 8e6
            elif data_mode == 4: # after DDC
                fs = 8e6
            elif data_mode == 5: # co-added ADC
                fs = 256e6
            else:
                raise Exception('Unknown data mode: %d' % data_mode)
        elif self.get_fw_type() in [dsp_interface.FW_16_CHAN_FULL, dsp_interface.FW_32_CHAN_FULL ]:
            if data_mode == 0: # FRDM
                fs = 16e6
                frdm_bits = 13
            elif data_mode == 1: # accum
                fs = 16e6
            elif data_mode == 2: # ???
                fs = 16e6
            elif data_mode == 3: # after arctan1
                fs = 16e6
            elif data_mode == 4: # after DDC
                fs = 16e6
            elif data_mode == 5: # co-added ADC
                fs = 256e6
            else:
                raise Exception('Unknown data mode: %d' % data_mode)
        elif self.get_fw_type() == dsp_interface.FW_AC_BIAS:
            if data_mode == 0: # FRDM
                fs = 128e6
                frdm_bits = 29
            elif data_mode == 1: # accum
                fs = 128e6
            elif data_mode == 2: # ???
                fs = 128e6
            elif data_mode == 3: # after arctan1
                fs = 256e6
            elif data_mode == 4: # after DDC
                fs = 128e6
            elif data_mode == 5: # co-added ADC
                fs = 256e6
            else:
                raise Exception('Unknown data mode: %d' % data_mode)
        else:
            raise Exception('Need to add fs values for this firmware type!')
            
        self.ui.label_fs.setText('%d' % fs)
        flux_ramp_freq = 1e3*self.ui.sb_flux_ramp_freq.value()
        samp_per_packet = self.dsp.read_int('data_channelSamp')
        num_samp = self.ui.sb_num_samples.value()
        npack = int(np.ceil(1.0 * num_samp / samp_per_packet))
        
        #TODO: Below seems wrong, should include FW_32_PFB
        if self.get_fw_type() in [dsp_interface.FW_128_CHAN,
                                  dsp_interface.FW_128_PFB,
                                  dsp_interface.FW_16_CHAN_FULL,
                                  dsp_interface.FW_32_CHAN_FULL,
                                  dsp_interface.FW_32_CHAN] and data_mode == 0:
            rd = self.dsp.take_data(npack, flux_ramp_freq, fs=fs, twos=False)
        else:
            rd = self.dsp.take_data(npack, flux_ramp_freq, fs=fs)

        def update_plot(plot_widget, data, plot_fft, mode0_phi0, title):
            if len(data) > 1e6:
                linespec = '.'
            else:
                linespec= '-'

            fft_window = str(self.ui.cb_fft_window.currentText())
            plot_widget.clear()
            if plot_fft:
                if data_mode == 0:
                    (F, Pxx) = scipy.signal.periodogram(data*1.0, flux_ramp_freq, window=fft_window)
                else:
                    (F, Pxx) = scipy.signal.periodogram(data*1.0, fs, window=fft_window)
                    
                Pxx = Pxx[F != 0]
                F = F[F != 0]
                Pxx = Pxx[F.argsort()]
                F.sort()

                if not (Pxx <= 0).any():
                    #print('take_data fft', Pxx)
                    if data_mode == 0:
                        if mode0_phi0:
                            # print('mode0', np.sqrt(Pxx)/2.0**frdm_bits/2)
                            plot_widget.figure.axes.loglog(F, np.sqrt(Pxx)/2.0**frdm_bits/2, linespec)
                            plot_widget.set_labels('Frequency (Hz)', 'Power Spectrum (Phi_0/rt-Hz)', '%s FFT' % title)
                        else:
                            plot_widget.figure.axes.loglog(F, np.sqrt(Pxx), linespec)
                            plot_widget.set_labels('Frequency (Hz)', 'Power Spectrum (/rt-Hz)', '%s FFT' % title)
                    else:
                        plot_widget.figure.axes.semilogy(F/1e6, Pxx, linespec)
                        plot_widget.set_labels('Frequency (MHz)', 'Power Spectrum (/Hz)', '%s FFT' % title)
                else:
                    print("Not plotting FFT because a value was below zero")

            else:
                if np.iscomplexobj(data):
                    plot_widget.figure.axes.plot(np.real(data), linespec)
                    plot_widget.figure.axes.plot(np.imag(data), linespec)
                else:
                    if data_mode == 0:
                        if mode0_phi0:
                            plot_widget.figure.axes.plot(data/2.0**frdm_bits/2, linespec)
                        else:
                            plot_widget.figure.axes.plot(data, linespec)
                    else:
                        plot_widget.figure.axes.plot(data, linespec)
                plot_widget.set_labels('Sample Number', 'Mode %d Output' % data_mode, title)
            plot_widget.update()

        if data_mode == 5:
            data = rd.data[:num_samp,0] + 1j*rd.data[:num_samp,1]
            update_plot(self.ui.plot_data1, data, False, False, 'Co-added ADC')
            update_plot(self.ui.plot_data2, data, True, False, 'Co-added ADC')
        elif self.get_fw_type() == dsp_interface.FW_128_CHAN and data_mode == 4:
            update_plot(self.ui.plot_data1, rd.data[:num_samp,0], False, False, 'After Bin Mix')
            update_plot(self.ui.plot_data2, rd.data[:num_samp,0], True, False, 'After Bin Mix')
        elif self.get_fw_type() == dsp_interface.FW_32_PFB and data_mode == 4:
            update_plot(self.ui.plot_data1, rd.data[:num_samp,0], False, False, 'After Bin Mix')
            update_plot(self.ui.plot_data2, rd.data[:num_samp,0], True, False, 'After Bin Mix')
        elif self.get_fw_type() == dsp_interface.FW_128_PFB and data_mode == 4:
            update_plot(self.ui.plot_data1, rd.data[:num_samp,0], False, False, 'After Bin Mix')
            update_plot(self.ui.plot_data2, rd.data[:num_samp,0], True, False, 'After Bin Mix')
        elif self.get_fw_type() in [dsp_interface.FW_16_CHAN_FULL, dsp_interface.FW_32_CHAN_FULL] and data_mode == 4:
            update_plot(self.ui.plot_data1, rd.data[:num_samp,0], False, False, 'Mode 4 Channel %d' % (self.ui.sb_streaming_channel.value()))
            update_plot(self.ui.plot_data2, rd.data[:num_samp,0], True, False, 'Mode 4 Channel %d' % (self.ui.sb_streaming_channel.value()))
        else:
            update_plot(self.ui.plot_data1,
                        rd.data[:num_samp, self.ui.cb_plots_top_ch.currentIndex()],
                        self.ui.cb_data_fft1.isChecked(),
                        self.ui.cb_data_phi0_1.isChecked(),
                        'Mode %d Channel %d' % (data_mode,self.ui.cb_plots_top_ch.currentIndex()))
            update_plot(self.ui.plot_data2,
                        rd.data[:num_samp,self.ui.cb_plots_bot_ch.currentIndex()],
                        self.ui.cb_data_fft2.isChecked(),
                        self.ui.cb_data_phi0_2.isChecked(),
                        'Mode %d Channel %d' % (data_mode,self.ui.cb_plots_bot_ch.currentIndex()))

class RegisterTableModel(QAbstractTableModel):

    def __init__(self, parent, *args):
        QAbstractTableModel.__init__(self, parent, *args)

        self.parent = parent

        self.header = [ 'Register', 'Value', 'Hex' ]

    def rowCount(self, parent):
        return len(self.parent.reg_list)

    def columnCount(self, parent):
        return len(self.header)

    def data(self, index, role):
        if not index.isValid():
            return None
        elif role != Qt.DisplayRole:
            return None

        if index.column() == 0:
            return self.parent.reg_list[index.row()].name
        elif index.column() == 1:
            return '%d' % self.parent.reg_list[index.row()].value
        elif index.column() == 2:
            return bare_hex(np.uint32(self.parent.reg_list[index.row()].value))

    def setData(self, index, value, role):
        (val, ok) = value.toInt()

        if ok:
            if index.column() == 0:
                return False
            elif index.column() == 1:
                self.parent.reg_list[index.row()].value = val
                self.parent.dsp.write_int(self.parent.reg_list[index.row()].name, val)

        return ok

    def flags(self, index):
        if index.column() == 1:
            return Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable
        else:
            return Qt.ItemIsSelectable | Qt.ItemIsEnabled

    def headerData(self, idx, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.header[idx]
        elif orientation == Qt.Vertical and role == Qt.DisplayRole:
            return '%d'%idx
        return None

    # def sort(self, col, order):
    #     """sort table by given column number col"""
    #     self.emit(SIGNAL("layoutAboutToBeChanged()"))
    #     self.mylist = sorted(self.mylist,
    #         key=operator.itemgetter(col))
    #     if order == Qt.DescendingOrder:
    #         self.mylist.reverse()
    #     self.emit(SIGNAL("layoutChanged()"))

class BRAMTableModel(QAbstractTableModel):

    def __init__(self, parent, *args):
        QAbstractTableModel.__init__(self, parent, *args)

        self.parent = parent

        self.header = [ 'Address', 'Value', 'Valid', 'Bin' ]

    def rowCount(self, parent):
        return len(self.parent.bram_list)

    def columnCount(self, parent):
        return len(self.header)

    def data(self, index, role):
        if not index.isValid():
            return None
        elif role != Qt.DisplayRole:
            return None

        addr = self.parent.bram_list[index.row()].addr
        value = self.parent.bram_list[index.row()].value
        if index.column() == 0:
            return addr
        elif index.column() == 1:
            return '0x' + bare_hex(value)
        elif index.column() == 2:
            return '%d' % ((value & (1 << 9)) > 0)
        elif index.column() == 3:
            return '%d' % (value & 0xFF)
    
    def flags(self, index):
        return Qt.ItemIsSelectable | Qt.ItemIsEnabled

    def headerData(self, idx, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.header[idx]
        elif orientation == Qt.Vertical and role == Qt.DisplayRole:
            return '%d'%idx
        return None

