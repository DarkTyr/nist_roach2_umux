import socket
import unittest
import subprocess
import os
import time
import numpy as np

class RUCTester(unittest.TestCase):

    def run_test(self, packs, stdout=False, suffix=None, raw=False, verbose=False):
        '''Start the ruc program, send data to it, and read the program's
        output. Verification of the output happens elsewhere, because the
        expected output depends on how the program is called'''

        # IP & port to listen on
        dest_ip_str = "127.0.0.1"
        dest_port = 5005

        # start the ruc program
        cmd = ["ruc", "8016", "%d" % len(packs), "--ip", dest_ip_str, "--port", "%d" % dest_port]
        if stdout:
            cmd = cmd + ["--stdout"]
        if suffix != None:
            cmd = cmd + ["--file", suffix]
        if raw:
            cmd = cmd + ["--raw"]
        if verbose:
            cmd = cmd + ["-v"]
        p = subprocess.Popen(cmd, bufsize=-1, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(0.01) # must sleep a bit to let ruc connect to socket

        # simple UDP server to send data to ruc program
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for pack in packs:
            data_str = "".join(map(chr, pack))
            sock.sendto(data_str, ("127.0.0.1", 5005))

        # get ruc's return value and output
        (str_out, str_err) = p.communicate()
        ret = p.returncode
        bytes_out = bytearray(str_out)
        return (ret, bytes_out, str_out, str_err)

    def runRandomNoParms(self, sizes, packs, raw=False):
        '''With no parameters, ruc simply runs, acquires the packets, and does
        nothing with them (nothing to a file, nothing to stdout). Kind-of silly
        behavior, but I test it anyway.'''
        (ret, bytes_out, str_out, str_err) = self.run_test(packs)

        self.assertEqual(0, ret)
        self.assertEqual("", str_out)
        self.assertEqual("", str_err)
    
    def makeHeader(self, packet_version, packet_type, n_chan, n_samp, flags, packet_num):
        n_chan_bytes = np.array([n_chan], dtype='>u2').tostring()
        n_samp_bytes = np.array([n_samp], dtype='>u2').tostring()
        flags_bytes = np.array([flags], dtype='>u2').tostring()
        packet_num_bytes = np.array([packet_num], dtype='>u8').tostring()

        header = [packet_version, packet_type, ord(n_chan_bytes[0]), ord(n_chan_bytes[1]),
                  ord(n_samp_bytes[0]), ord(n_samp_bytes[1]), ord(flags_bytes[0]), ord(flags_bytes[1]),
                  ord(packet_num_bytes[0]), ord(packet_num_bytes[1]), ord(packet_num_bytes[2]), ord(packet_num_bytes[3]), 
                  ord(packet_num_bytes[4]), ord(packet_num_bytes[5]), ord(packet_num_bytes[6]), ord(packet_num_bytes[7])]
        return header

    def runRandomVerbose(self, sizes, raw=False):
        '''The point of this test is to verify that ruc interprets the header
        correctly. So we generate random data for each field, and then verify
        it.'''
        packet_version = np.random.randint(256)
        packet_type = np.random.randint(256)
        n_chan = np.random.randint(65535) + 1
        n_samp = np.random.randint(65535) + 1
        word_len = [1, 2, 4, 8][np.random.randint(4)]
        is_signed = np.random.randint(2)
        is_complex = np.random.randint(2)
        packet_num = np.random.randint(256**4)

        flags = 0x00
        if is_signed:
            flags = flags | 0x04
        if is_complex:
            flags = flags | 0x10
        if word_len == 1:
            flags = flags | 0x00
        elif word_len == 2:
            flags = flags | 0x01 
        elif word_len == 4:
            flags = flags | 0x02 
        elif word_len == 8:
            flags = flags | 0x03 

        header = self.makeHeader(packet_version, packet_type, n_chan, n_samp, flags, packet_num)
        body = np.random.randint(255, size=np.random.randint(64)).tolist()
        packs = [ header + body ]

        # build up expected output string
        if is_signed:
            signed_txt = "signed"
        else:
            signed_txt = "unsigned"
        if is_complex:
            complex_txt = "complex"
        else:
            complex_txt = "real"
        expected_header = "Received %d bytes: packet 0 [ %d type/vers %d/%d nchan/nsamp %d/%d flags 0x%x (%d byte %s %s) ]: " % (16 + len(body), packet_num, packet_version, packet_type, n_chan, n_samp, flags, word_len, signed_txt, complex_txt)
        
        # maybe someday test this too
        #expected_body = ''.join(['%02x' % x for x in body[:32]]).strip() + " ..."

        (ret, bytes_out, str_out, str_err) = self.run_test(packs, verbose=True)

        self.assertEqual(0, ret)
        self.assertEqual(expected_header, str_out[:len(expected_header)])
        #self.assertEqual(expected_body, str_out.strip()[len(expected_header):])
        self.assertEqual("", str_err)
    

    def runRandomStdOut(self, sizes, packs, raw=False):
        (ret, bytes_out, str_out, str_err) = self.run_test(packs, stdout=True, raw=raw)

        self.assertEqual(0, ret)
        npack = len(packs)
        if raw:
            self.assertEqual(len(bytes_out), npack*16 + sum(sizes))
            for k in xrange(npack):
                #print 'sdf', 16+16 + sum(sizes[:k]), 16+16+sum(sizes[:k+1])
                self.assertEqual(bytes_out[16*k+sum(sizes[:k]):16*(k+1)+sum(sizes[:k+1])], bytearray(packs[k]))
        else:
            self.assertEqual(len(bytes_out), 16 + 16 + sum(sizes))
            self.assertEqual(np.fromstring(str_out[2:6], dtype='<u4'), npack)
            self.assertEqual(bytes_out[16:16+16], bytearray(packs[0][:16]))
            for k in xrange(npack):
                #print 'sdf', 16+16 + sum(sizes[:k]), 16+16+sum(sizes[:k+1])
                self.assertEqual(bytes_out[16+16 + sum(sizes[:k]):16+16+sum(sizes[:k+1])], bytearray(packs[k][16:]))
        self.assertEqual(str_err, '')

    def runRandomFile(self, sizes, packs, raw):
        (ret, bytes_out, str_out, str_err) = self.run_test(packs, suffix='tmp', raw=raw)

        self.assertEqual(0, ret)

        try:
            fname = str_out.strip()
            self.assertEqual(len(fname), 14)
            self.assertEqual(fname[-4:], "_tmp")
            with open(fname) as f:
                content = f.read()

            npack = len(packs)
            if raw:
                self.assertEqual(len(content), npack*16 + sum(sizes))
                for k in xrange(npack):
                    pass
                    #print 'sdf', 16+16 + sum(sizes[:k]), 16+16+sum(sizes[:k+1])
                    self.assertEqual(content[16*k+sum(sizes[:k]):16*(k+1)+sum(sizes[:k+1])],
                                     bytearray(packs[k]))
            else:
                self.assertEqual(len(content), 16 + 16 + sum(sizes))
                self.assertEqual(np.fromstring(content[2:6], dtype='<u4'), npack)
                self.assertEqual(content[16:16+16], bytearray(packs[0][:16]))
                for k in xrange(npack):
                    #print 'sdf', 16+16 + sum(sizes[:k]), 16+16+sum(sizes[:k+1])
                    self.assertEqual(content[16+16 + sum(sizes[:k]):16+16+sum(sizes[:k+1])],
                                     bytearray(packs[k][16:]))
        finally:
            os.remove(fname)

        self.assertEqual(str_err, '')

    def makeRandomPackets(self, npack, sizes):
        '''Recall that ruc in --stdout and --file modes simply passes through data; it makes
        no attempt to interpret or validate the packets headers. It doesn't even
        check that all packets are the same size. So it is OK to randomly generate the data'''
        packs = []
        for k in xrange(npack):
            header = np.random.randint(255, size=16).tolist()
            body = np.random.randint(255, size=sizes[k]).tolist()
            data = header + body
            packs.append(data)
        return packs

    def testOnePacket(self):
        packs = self.makeRandomPackets(1, [1000])
        self.runRandomNoParms([1000], packs, raw=True)
        self.runRandomNoParms([1000], packs, raw=False)
        self.runRandomFile([1000], packs, raw=False)
        self.runRandomFile([1000], packs, raw=True)
        self.runRandomStdOut([1000], packs)
        self.runRandomStdOut([1000], packs, raw=True)

    def testOnePacketEmptyBody(self):
        packs = self.makeRandomPackets(1, [0])
        self.runRandomNoParms([0], packs, raw=False)
        self.runRandomNoParms([0], packs, raw=True)
        self.runRandomFile([0], packs, raw=False)
        self.runRandomFile([0], packs, raw=True)
        self.runRandomStdOut([0], packs)
        self.runRandomStdOut([0], packs, raw=True)

    def testTwoPacket(self):
        packs = self.makeRandomPackets(2, [3000, 3000])
        self.runRandomNoParms([3000, 3000], packs, raw=False)
        self.runRandomNoParms([3000, 3000], packs, raw=True)
        self.runRandomFile([3000, 3000], packs, raw=False)
        self.runRandomFile([3000, 3000], packs, raw=True)
        self.runRandomStdOut([3000, 3000], packs)
        self.runRandomStdOut([3000, 3000], packs, raw=True)

    def testTwoPacketEmptyBody(self):
        packs = self.makeRandomPackets(2, [0, 0])
        self.runRandomNoParms([0, 0], packs, raw=False)
        self.runRandomNoParms([0, 0], packs, raw=True)
        self.runRandomFile([0, 0], packs, raw=False)
        self.runRandomFile([0, 0], packs, raw=True)
        self.runRandomStdOut([0, 0], packs)
        self.runRandomStdOut([0, 0], packs, raw=True)

    def testRandomStdOut(self):
        for k in xrange(10):
            npack = np.random.randint(100)+1
            sizes = np.random.randint(8000-16, size=npack)+1
            packs = self.makeRandomPackets(npack, sizes)
            self.runRandomNoParms(sizes, packs, raw=False)
            self.runRandomNoParms(sizes, packs, raw=True)
            self.runRandomFile(sizes, packs, raw=False)
            self.runRandomFile(sizes, packs, raw=True)
            self.runRandomStdOut(sizes, packs)
            self.runRandomStdOut(sizes, packs, raw=True)

    def testOnePacketVerbose(self):
        for k in xrange(100):
            self.runRandomVerbose([4])

    # xxx to-add: packet contains < 16 bytes (so header totally malformed)

if __name__ == '__main__':
    unittest.main()

