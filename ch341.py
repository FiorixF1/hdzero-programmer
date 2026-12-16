import ctypes
import glob
import zlib
import time
import sys
import os
from ctypes import create_string_buffer
import tkinter as tk
from tkinter import ttk
from global_var import *
from ctypes import *
import global_var
import subprocess
import zipfile
import platform
from program_radio import my_radio



class windows_driver(object):
    def __init__(self):
        self.dll = None
        self.iIndex = 0
        self.is_open = False

        if getattr(sys, 'frozen', False):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))

        driver_path = os.path.join(base_path, "resource", "driver")

        # Select DLL according to Python architecture
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            dll_filename = "CH341DLLA64.DLL"
        else:
            dll_filename = "CH341DLL.DLL"

        self.dll_name = os.path.join(driver_path, dll_filename)

    def load(self):
        try:
            print(f"Loading CH341 DLL: {self.dll_name}")
            self.dll = ctypes.WinDLL(self.dll_name)
            print("CH341 DLL loaded successfully")

        except OSError as e:
            print(f"Error loading CH341 DLL: {e}")
            print(f"Windows error code: {e.winerror}")

            # Install driver only if necessary.
            # A DLL architecture mismatch cannot be fixed by reinstalling.
            if not os.path.exists(self.dll_name):
                print("CH341 DLL not found!")
                return

            print("CH341 DLL exists but could not be loaded.")

    def open_device(self):
        if self.is_open:
            return self.iIndex
        result = self.dll.CH341OpenDevice(self.iIndex)
        if result >= 0:
            self.is_open = True
        return result

    def close_device(self):
        if self.is_open and self.dll is not None:
            self.dll.CH341CloseDevice(self.iIndex)
        self.is_open = False

    def get_version(self):
        return self.dll.CH341GetVersion()

    def get_driver_version(self):
        return self.dll.CH341GetDrvVersion()

    def get_chip_version(self):
        return self.dll.CH341GetVerIC(self.iIndex)

    def set_stream(self, cs):
        if cs == True:
            self.dll.CH341SetStream(self.iIndex, 0x80)
        else:
            self.dll.CH341SetStream(self.iIndex, 0x81)

    def stream_spi4(self, command, ilength, iobuffer):
        self.dll.CH341StreamSPI4(
            self.iIndex, command, ilength, iobuffer)

    def set_output(self, a, b, c):
        self.dll.CH341SetOutput(self.iIndex, a, b, c)

    def read_I2C(self, device, addr, iobuffer):
        self.dll.CH341ReadI2C(self.iIndex, device, addr, iobuffer)

    def write_I2C(self, device, addr, byte):
        self.dll.CH341WriteI2C(self.iIndex, device, addr, byte)

    def set_delay_ms(self, ms):
        self.dll.CH341SetDelaymS(self.iIndex, ms)



class linux_driver(object):
    def __init__(self):
        self.dll = None
        self.dll_name = "./resource/driver/libch347.so"
        self.iIndex = 0
        self.is_open = False
        self.i2c_buf = create_string_buffer(4)

    def load(self):
        try:
            self.dll = cdll.LoadLibrary(self.dll_name)
        except Exception as e:
            print(f"Error when loading CH341 driver: {e}")

    def open_device(self):
        # Keep one native handle per driver instance.
        if self.is_open:
            return self.iIndex
        devices = sorted(glob.glob('/dev/ch34x_pis[0-9]*'))
        if not devices or self.dll is None:
            return -1
        result = self.dll.CH34xOpenDevice(devices[0].encode())
        if result >= 0:
            self.iIndex = result
            self.is_open = True
        return result

    def close_device(self):
        if self.is_open and self.dll is not None:
            self.dll.CH34xCloseDevice(self.iIndex)
        self.is_open = False

    def get_version(self):
        return self.dll.CH34xGetVersion()

    def get_driver_version(self):
        return self.dll.CH34xGetDrvVersion() 

    def get_chip_version(self):
        ver_str = create_string_buffer(1)
        self.dll.CH34x_GetChipVersion(self.iIndex, ver_str)
        return int.from_bytes(ver_str[0], byteorder='big')

    def set_stream(self, cs):
        if cs == True:
            self.dll.CH34xSetStream(self.iIndex, 0x80)
        else:
            self.dll.CH34xSetStream(self.iIndex, 0x81)

    def stream_spi4(self, command, ilength, iobuffer):
        self.dll.CH34xStreamSPI4(
            self.iIndex, command, ilength, iobuffer)

    def set_output(self, a, b, c):
        self.dll.CH34xSetOutput(self.iIndex, a, b, c)

    # HUGE THANKS TO THIS GUY
    # https://www.onetransistor.eu/2017/09/ch341a-usb-i2c-programming.html
    def read_I2C(self, device, addr, iobuffer):
        self.i2c_buf[0] = device << 1
        self.i2c_buf[1] = addr
        self.dll.CH34xStreamI2C(self.iIndex, 2, self.i2c_buf, 1, iobuffer)

    def write_I2C(self, device, addr, byte):
        self.i2c_buf[0] = device << 1
        self.i2c_buf[1] = addr
        self.i2c_buf[2] = byte
        self.dll.CH34xStreamI2C(self.iIndex, 3, self.i2c_buf, 0, None)

    def set_delay_ms(self, ms):
        self.dll.CH34xSetDelaymS(self.iIndex, ms)



class ch341_class(object):

    def __init__(self):
        FW_5680SIZE = 65536
        FW_FPGASIZE = 2*1024*1024
        FW_8339SIZE = 10*1024*1024
        self.fw_5680_size = 0
        self.fw_5680_buf = create_string_buffer(FW_5680SIZE)
        self.fw_fpga_size = 0
        self.fw_fpga_buf = create_string_buffer(FW_FPGASIZE)
        self.fw_8339_size = 0
        self.fw_8339_buf = create_string_buffer(FW_8339SIZE)

        self.dll_object = None
        self.target = -1
        self.status = ch341_status.IDLE.value        # idle
        self.read_setting_flag = 1

        # ------ monitor -------------
        self.addr_brightness = 0x22
        self.addr_contrast = 0x23
        self.addr_saturation = 0x24
        self.addr_backlight = 0x25
        self.addr_cell_count = 0x26
        self.addr_warning_cell_voltage = 0x27
        self.addr_osd = 0x28
        self.addr_fpga_device = 0x65  # 7bit address

        self.target_id = 0
        self.fw_path = ""

        self.written_len = 0
        self.to_write_len = 100

        self.monitor_connected = 0
        self.iolength = 6
        self.iobuffer = create_string_buffer(65544)
        self.rdbuffer = [0] * 256
        self.write_crc = 0
        self.read_crc = 0

        # --------- event vrx ------------------------
        self.WRITE_ENABLE = 0x06
        self.WRITE_DISABLE = 0x04
        self.READ_STATUS_REG1 = 0x05
        self.READ_STATUS_REG2 = 0x35
        self.READ_DATA = 0x03
        self.EWSR = 0x50
        self.FAST_READ = 0x0B
        self.PAGE_PROGRAM = 0x02  # Byte Prog Mode
        self.SECTOR_ERASE_4K = 0x20  # Erase 4 KByte of memory array
        self.BLOCK_ERASE_32K = 0x52  # Erase 32 KByte block of memory array
        self.BLOCK_ERASE_64K = 0xD8  # Erase 64 KByte block of memory array
        self.CHIP_ERASE = 0xC7  # Erase one chip flash
        self.SELECT_FPGA_5680 = 0x80
        self.FLASH_STATUS = 0x05  # read flash status
        self.FLASH_SET_5680 = 0xffff40ff
        self.FLASH_SET_FPGA = 0xffff80ff
        self.FLASH_BASE_ADDR = 0x00

        self.buffer_size = 2560
        self.write_buffer = create_string_buffer(self.buffer_size)

        if sys.platform.startswith('linux'):
            self.dll_object = linux_driver()
        else:
            self.dll_object = windows_driver()

        self.dll_object.load()

    def parse_monitor_fw(self, fw_path):
        try:
            with open(fw_path, "rb") as file:
                file.seek(2)
                self.fw_5680_size = int.from_bytes(
                    file.read(4), byteorder='little')
                self.fw_fpga_size = int.from_bytes(
                    file.read(4), byteorder='little')
                self.fw_8339_size = int.from_bytes(
                    file.read(4), byteorder='little')
                if self.fw_5680_size < 65536 and self.fw_fpga_size < 10000000 and self.fw_8339_size < 10000000:
                    self.fw_5680_buf = file.read(self.fw_5680_size)
                    self.fw_fpga_buf = file.read(self.fw_fpga_size)
                    self.fw_8339_buf = file.read(self.fw_8339_size)
                    return 1
                else:
                    return 0
        except:
            return 0

    def parse_event_vrx_fw(self, fw_path):
        try:
            with open(fw_path, "rb") as file:
                file_size = os.path.getsize(fw_path)
                head_size = file.read(8)
                self.fw_5680_size = int(head_size) - 2560
                self.fw_fpga_size = file_size - 8 - self.fw_5680_size
                if self.fw_5680_size < 65536 and self.fw_fpga_size < 10000000:
                    return 1
                else:
                    return 0
        except:
            return 0

    def parse_radio_fw(self, fw_path):
        try:
            with zipfile.ZipFile(fw_path, "r") as z:
                z.extractall("resource/")
            return 1
        except:
            return 0


    def ch341read_i2c(self, addr):
        self.dll_object.read_I2C(self.addr_fpga_device, addr, self.iobuffer)
        return int.from_bytes(self.iobuffer[0], byteorder='big')

    def read_setting(self):
        global_var.brightness = self.ch341read_i2c(self.addr_brightness)
        global_var.contrast = self.ch341read_i2c(self.addr_contrast)
        global_var.saturation = self.ch341read_i2c(self.addr_saturation)
        global_var.backlight = self.ch341read_i2c(self.addr_backlight)
        global_var.cell_count = self.ch341read_i2c(self.addr_cell_count)
        global_var.warning_cell_voltage = self.ch341read_i2c(
            self.addr_warning_cell_voltage)
        global_var.osd = self.ch341read_i2c(self.addr_osd)
        
        fpga_version = self.ch341read_i2c(0xff)
        print(f"cell:{global_var.cell_count:d} warning_cell:{global_var.warning_cell_voltage:d} fpga_version:0x{fpga_version:2x}")

    def set_stream(self, cs):
        self.dll_object.set_stream(cs)

    def stream_spi4(self):
        self.dll_object.stream_spi4(0x80, self.ilength, self.iobuffer)

    def flash_switch0(self):
        self.dll_object.set_output(0x03, 0x0000FF00, 0x4300)

    def flash_switch1(self):
        self.dll_object.set_output(0x03, 0x0000FF00, 0x8300)

    def flash_switch2(self):
        self.dll_object.set_output(0x03, 0x0000FF00, 0xc800)

    def flash_release(self):
        self.dll_object.set_output(0x03, 0x0000FF00, 0xc200)

    def flash_read_id(self):
        self.iobuffer[0] = 0x9f
        self.iobuffer[1] = 0x9f
        self.iobuffer[2] = 0x9f
        self.iobuffer[3] = 0x9f
        self.iobuffer[4] = 0x9f
        self.iobuffer[5] = 0x9f
        self.ilength = 6

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

        return int.from_bytes(self.iobuffer[1], byteorder='big') * 256 * 256 \
            + int.from_bytes(self.iobuffer[2], byteorder='big') * 256 \
            + int.from_bytes(self.iobuffer[3], byteorder='big')

    def flash_write_enable(self):
        self.iobuffer[0] = 0x06
        self.ilength = 1

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

    def flash_erase_block64(self):
        self.iobuffer[0] = 0xd8
        self.iobuffer[1] = 0
        self.iobuffer[2] = 0
        self.iobuffer[3] = 0
        self.ilength = 4

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

    def flash_erase_block64_m(self, addr):
        self.iobuffer[0] = 0xd8
        self.iobuffer[1] = (addr >> 16) & 0xff
        self.iobuffer[2] = (addr >> 8) & 0xff
        self.iobuffer[3] = (addr >> 0) & 0xff
        self.ilength = 4

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

    def flash_erase_section(self, addr):
        self.iobuffer[0] = 0x20
        self.iobuffer[1] = (addr >> 16) & 0x1f
        self.iobuffer[2] = (addr >> 8) & 0x1f
        self.iobuffer[3] = (addr >> 0) & 0x1f
        self.ilength = 4

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

    def flash_write_disable(self):
        self.iobuffer[0] = 0x04
        self.ilength = 1

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

    def flash_is_busy(self):
        self.iobuffer[0] = 0x05
        self.iobuffer[1] = 0x00
        self.ilength = 2

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

        return (int.from_bytes(self.iobuffer[1], byteorder='little') & 1)

    def flash_erase_flash(self, block):
        self.flash_write_enable()
        self.flash_erase_block64_m(block)
        self.flash_wait_busy()
        self.flash_write_disable()

    def flash_wait_busy(self):
        while True:
            if self.flash_is_busy() == 0:
                return

    def flash_erase_vtx(self):
        self.flash_write_enable()
        self.flash_erase_block64()
        self.flash_wait_busy()
        self.flash_write_disable()

        self.flash_write_enable()
        self.flash_erase_section(65536)
        self.flash_wait_busy()
        self.flash_write_disable()

    def flash_write_page(self, base_address, length, fw):
        self.iobuffer[0] = 0x02
        self.iobuffer[1] = (base_address >> 16) & 0xff
        self.iobuffer[2] = (base_address >> 8) & 0xff
        self.iobuffer[3] = (base_address >> 0) & 0xff
        self.ilength = 4 + length

        for i in range(length):
            try:
                self.iobuffer[4+i] = fw[i]
            except:
                self.iobuffer[4+i] = 0xff

            self.write_crc += int.from_bytes(
                self.iobuffer[4 + i], byteorder='little')

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

    def flash_read_page(self, base_address, length):
        self.iobuffer[0] = 0x03
        self.iobuffer[1] = (base_address >> 16) & 0xff
        self.iobuffer[2] = (base_address >> 8) & 0xff
        self.iobuffer[3] = (base_address >> 0) & 0xff
        self.ilength = 4 + length

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

        for i in range(256):
            self.read_crc += int.from_bytes(
                self.iobuffer[4 + i], byteorder='little')

    def flash_read_file(self):
        self.read_crc = 0
        self.crc_table = dict()

        buffer = bytes()
        dump = open('dump.bin', 'wb')

        for page in range(256):
            baseAddress = page << 8

            self.iobuffer[0] = 0x03
            self.iobuffer[1] = (baseAddress >> 16) & 0xff
            self.iobuffer[2] = (baseAddress >> 8) & 0xff
            self.iobuffer[3] = baseAddress & 0xff
            self.iobuffer[4] = 0x00
            self.ilength = 260

            self.set_stream(0)
            self.stream_spi4()
            self.set_stream(1)

            for i in range(0, 256):
                self.read_crc += int.from_bytes(
                    self.iobuffer[4 + i], byteorder='big')
                self.read_crc &= 0xffff
                buffer += self.iobuffer[4 + i]
            self.crc_table[page+1] = "0x"+hex(zlib.crc32(buffer) & 0xffffffff)[2:].rjust(8, '0')

        dump.write(buffer)
        dump.close()

    def connect_vtx(self):
        if self.dll_object.open_device() < 0:
            return 0

        # Keep the handle open on success for the following flash operation.
        # Release it on every failed probe so a later Detect can retry.
        if self.dll_object.get_chip_version() == 0:
            self.dll_object.close_device()
            return 0

        self.flash_switch0()
        flash_id_0 = self.flash_read_id()
        self.flash_switch1()
        flash_id_1 = self.flash_read_id()
        self.flash_switch2()
        flash_id_2 = self.flash_read_id()
        if (flash_id_0 == flash_id_1 == flash_id_2 and
                flash_id_0 in (0xEF4014, 0x5E6014)):
            return 1

        self.dll_object.close_device()
        return 0

    def flash_read_target_id(self):
        raddr = 0x10000
        self.iobuffer[0] = 0x03
        self.iobuffer[1] = (raddr >> 16) & 0xff
        self.iobuffer[2] = (raddr >> 8) & 0xff
        self.iobuffer[3] = raddr & 0xff
        self.iobuffer[4] = 0x00
        self.ilength = 16

        self.set_stream(0)
        self.stream_spi4()
        self.set_stream(1)

        return int.from_bytes(self.iobuffer[4], byteorder='big')

    def flash_write_target_id(self):
        self.flash_write_enable()
        self.flash_write_page(65536, 1, [self.target_id])
        self.flash_write_disable()
        self.flash_wait_busy()

    def flash_write_fw(self):
        size = os.path.getsize(self.fw_path)
        file = open(self.fw_path, "rb")
        fw = file.read()

        page_number = (size + (1 << 8) - 1) >> 8
        self.write_crc = 0
        self.read_crc = 0

        for page in range(page_number):
            base_address = page << 8
            self.flash_write_enable()
            self.flash_write_page(base_address, 256, fw[base_address:])
            self.flash_write_disable()
            self.flash_wait_busy()
            
            self.flash_read_page(base_address, 256)
            
            my_ch341.written_len += 256
        
        if self.write_crc == self.read_crc:
            return 1
        else:
            return 0

    def connect_monitor(self, sleep_sec):
        if self.dll_object.open_device() < 0:
            print("Monitor probe: unable to open CH34x device")
            return 0

        if self.dll_object.get_chip_version() == 0:
            print("Monitor probe: CH34x chip version check failed")
            self.dll_object.close_device()
            return 0

        time.sleep(sleep_sec)
        self.flash_switch1()
        flash_id = self.flash_read_id()
        if flash_id == 0xEF4018:
            return 1

        print(f"Monitor not detected: SPI flash ID 0x{flash_id:06X} (expected 0xEF4018)")
        self.dll_object.close_device()
        return 0

    def fw_write_to_flash(self, fw_buf, fw_size):
        page_number = (fw_size + (1 << 8) - 1) >> 8
        for page in range(page_number):
            block = page << 8
            if (block & 0xffff) == 0:
                self.flash_erase_flash(block)

            base_address = page << 8
            self.flash_write_enable()
            self.flash_write_page(base_address, 256, fw_buf[base_address:])
            self.flash_write_disable()
            self.flash_wait_busy()
            my_ch341.written_len += 256
        """
        for page in range(page_number):
            base_address = page << 8
            self.flash_read_page(base_address, 256)
            
            for i in range(256):
                self.read_crc += int.from_bytes(self.rdbuffer[i], byteorder='little')
        """

    # ---------------- event_vrx --------------------------------
    def connect_event_vrx(self):
        """Open and initialize the CH34x handle for Event VRX programming.

        On success the handle intentionally remains open across firmware
        download and flashing. Every failed probe releases it immediately.
        """
        if self.dll_object.open_device() < 0:
            return 0
        try:
            # Required by the Linux CH34x driver; harmless on Windows.
            if self.dll_object.get_chip_version() == 0:
                self.dll_object.close_device()
                return 0
            self.dll_object.set_stream(0)
            return 1
        except Exception as exc:
            print(f"Event VRX connection failed: {exc}")
            self.dll_object.close_device()
            return 0

    def FlashChipErase(self):
        self.dll_object.set_stream(1)

        self.iobuffer[0] = self.WRITE_ENABLE
        self.dll_object.stream_spi4(
            self.SELECT_FPGA_5680, 1, self.iobuffer)

        self.iobuffer[0] = self.CHIP_ERASE
        self.dll_object.stream_spi4(
            self.SELECT_FPGA_5680, 1, self.iobuffer)

        self.iobuffer[0] = self.WRITE_DISABLE
        self.dll_object.stream_spi4(
            self.SELECT_FPGA_5680, 1, self.iobuffer)

    def data_cpy(self, dest, dst_off, src, src_off, length):
        for i in range(length):
            dest[dst_off+i] = src[src_off+i]

    def write_SPI(self, addr, data_buf, size):
        temp_write_buffer = create_string_buffer(int(PAGE_SIZE+HEAD_SIZE))
        self.dll_object.set_stream(1)

        page = 0
        while size > PAGE_SIZE:
            temp_write_buffer[0] = self.WRITE_ENABLE
            self.dll_object.stream_spi4(
                self.SELECT_FPGA_5680, 1, temp_write_buffer)

            temp_write_buffer[0] = self.PAGE_PROGRAM
            temp_write_buffer[1] = ((addr & 0xFF0000) >> 16)
            temp_write_buffer[2] = ((addr & 0x00FF00) >> 8)
            temp_write_buffer[3] = (addr & 0x0000FF)

            self.data_cpy(temp_write_buffer, HEAD_SIZE, data_buf,
                          (page * PAGE_SIZE), PAGE_SIZE)
            self.dll_object.stream_spi4(self.SELECT_FPGA_5680, int(
                PAGE_SIZE+HEAD_SIZE), temp_write_buffer)

            temp_write_buffer[0] = self.WRITE_DISABLE
            self.dll_object.stream_spi4(
                self.SELECT_FPGA_5680, 1, temp_write_buffer)
            self.dll_object.set_delay_ms(2)

            size -= PAGE_SIZE
            page += 1
            addr += PAGE_SIZE

        temp_write_buffer[0] = self.WRITE_ENABLE
        self.dll_object.stream_spi4(
            self.SELECT_FPGA_5680, 1, temp_write_buffer)

        temp_write_buffer[0] = self.PAGE_PROGRAM
        temp_write_buffer[1] = ((addr & 0xFF0000) >> 16)
        temp_write_buffer[2] = ((addr & 0x00FF00) >> 8)
        temp_write_buffer[3] = (addr & 0x0000FF)
        if size < PAGE_SIZE:
            self.data_cpy(temp_write_buffer, HEAD_SIZE,
                          data_buf, (page * PAGE_SIZE), size)
        else:
            self.data_cpy(temp_write_buffer, HEAD_SIZE, data_buf,
                          (page * PAGE_SIZE), PAGE_SIZE)

        self.dll_object.stream_spi4(self.SELECT_FPGA_5680, int(
            PAGE_SIZE+HEAD_SIZE), temp_write_buffer)

        temp_write_buffer[0] = self.WRITE_DISABLE
        self.dll_object.stream_spi4(
            self.SELECT_FPGA_5680, 1, temp_write_buffer)

    def write_event_vrx_fw_to_flash(self, path):
        with open(path, "rb") as fw_file:
            head_size = fw_file.read(8)
            file5680_size = int(head_size) - 2560
            print("file: ", path)

            # erase 5680 flash
            my_ch341.written_len += 15 * PAGE_SIZE
            self.dll_object.set_output(0x03, 0xffffffff, self.FLASH_SET_5680)
            time.sleep(0.01)
            self.FlashChipErase()
            my_ch341.written_len += 15 * PAGE_SIZE
            time.sleep(1)

            # erase fpga flash
            self.dll_object.set_output(0x03, 0xffffffff, self.FLASH_SET_FPGA)
            time.sleep(0.01)
            self.FlashChipErase()
            my_ch341.written_len += 15 * PAGE_SIZE
            for _ in range(65):
                time.sleep(1)
                my_ch341.written_len += 10 * PAGE_SIZE

            # write 5680 data to flash
            self.dll_object.set_output(0x03, 0xffffffff, self.FLASH_SET_5680)
            time.sleep(0.01)
            fw_file.seek(8)

            page = 0
            remaining = file5680_size
            while remaining > self.buffer_size:
                self.write_buffer = fw_file.read(self.buffer_size)
                if len(self.write_buffer) != self.buffer_size:
                    raise IOError("Unexpected end of Event VRX firmware (5680 image)")
                self.write_SPI(self.FLASH_BASE_ADDR + (page * self.buffer_size),
                               self.write_buffer, self.buffer_size)
                my_ch341.written_len += 15 * PAGE_SIZE
                time.sleep(0.1)
                page += 1
                remaining -= self.buffer_size

            # Write the final page (also handles images whose size is an
            # exact multiple of buffer_size, without writing past the image).
            if remaining > 0:
                self.write_buffer = fw_file.read(remaining)
                if len(self.write_buffer) != remaining:
                    raise IOError("Unexpected end of Event VRX firmware (5680 final page)")
                self.write_SPI(self.FLASH_BASE_ADDR + (page * self.buffer_size),
                               self.write_buffer, remaining)
            time.sleep(1)
            my_ch341.written_len += 15 * PAGE_SIZE

            # write FPGA data to flash
            self.dll_object.set_output(0x03, 0xffffffff, self.FLASH_SET_FPGA)
            page = 0
            while True:
                self.write_buffer = fw_file.read(self.buffer_size)
                if not self.write_buffer:
                    break
                self.write_SPI(self.FLASH_BASE_ADDR + (page * self.buffer_size),
                               self.write_buffer, len(self.write_buffer))
                time.sleep(0.1)
                my_ch341.written_len += 9 * PAGE_SIZE
                page += 1
                if len(self.write_buffer) != self.buffer_size:
                    break

        self.dll_object.set_output(0x03, 0xffffffff, self.FLASH_SET_FPGA)


my_ch341 = ch341_class()


def ch341_thread_proc():
    while True:
        if my_ch341.status == ch341_status.STATUS_EXIT.value:
            sys.exit()

        if my_ch341.status == ch341_status.VTX_DISCONNECTED.value:  # connect vtx
            if my_ch341.connect_vtx() == 1:
                my_ch341.status = ch341_status.VTX_CONNECTED.value
            else:
                time.sleep(0.1)

        elif my_ch341.status == ch341_status.VTX_UPDATE.value:
            my_ch341.written_len = 0
            try:
                my_ch341.to_write_len = os.path.getsize(my_ch341.fw_path)
                if my_ch341.to_write_len == 0 or my_ch341.to_write_len >= 65536:
                    my_ch341.status = ch341_status.VTX_FW_ERROR.value
                elif my_ch341.dll_object.open_device() < 0:
                    my_ch341.status = ch341_status.VTX_UPDATE_FAILED.value
                else:
                    my_ch341.flash_erase_vtx()
                    my_ch341.flash_write_target_id()
                    if my_ch341.flash_write_fw() == 1:
                        my_ch341.status = ch341_status.VTX_UPDATEDONE.value
                    else:
                        my_ch341.status = ch341_status.VTX_UPDATE_FAILED.value
            except Exception as exc:
                print(f"VTX flash failed: {exc}")
                my_ch341.status = ch341_status.VTX_UPDATE_FAILED.value
            finally:
                my_ch341.dll_object.close_device()

        # -------- Monitor -----------------
        elif my_ch341.status == ch341_status.MONITOR_CHECK_ALIVE.value:
            # Probe only while disconnected. Avoid repeatedly opening and
            # interrogating an already connected CH34x device.
            if my_ch341.monitor_connected == 0:
                if my_ch341.connect_monitor(0.35) == 1:
                    try:
                        time.sleep(0.5)
                        my_ch341.read_setting()
                        my_ch341.monitor_connected = 1
                    except Exception as exc:
                        print(f"Monitor initialization failed: {exc}")
                        my_ch341.monitor_connected = 0
                        my_ch341.dll_object.close_device()
                else:
                    time.sleep(0.5)
            else:
                time.sleep(0.1)

        elif my_ch341.status == ch341_status.MONITOR_UPDATE.value:
            monitor_flash_started = False
            try:
                if my_ch341.parse_monitor_fw(my_ch341.fw_path) == 0:
                    my_ch341.status = ch341_status.MONITOR_FW_ERROR.value
                elif my_ch341.dll_object.open_device() < 0:
                    my_ch341.status = ch341_status.MONITOR_FW_ERROR.value
                else:
                    monitor_flash_started = True
                    my_ch341.flash_switch0()
                    my_ch341.fw_write_to_flash(
                        my_ch341.fw_5680_buf, my_ch341.fw_5680_size)
                    my_ch341.flash_switch1()
                    my_ch341.fw_write_to_flash(
                        my_ch341.fw_fpga_buf, my_ch341.fw_fpga_size)
                    my_ch341.flash_switch2()
                    my_ch341.fw_write_to_flash(
                        my_ch341.fw_8339_buf, my_ch341.fw_8339_size)
                    my_ch341.status = ch341_status.MONITOR_UPDATEDONE.value
            except Exception as exc:
                print(f"Monitor flash failed: {exc}")
                my_ch341.status = ch341_status.MONITOR_FW_ERROR.value
            finally:
                # Release the selected flash before closing the CH34x handle.
                if monitor_flash_started and getattr(my_ch341.dll_object, "is_open", False):
                    try:
                        my_ch341.flash_release()
                    except Exception as exc:
                        print(f"Monitor flash release failed: {exc}")
                my_ch341.dll_object.close_device()
                my_ch341.monitor_connected = 0

        # ---------------------- event_vrx ------------------------------------
        elif my_ch341.status == ch341_status.EVENT_VRX_DISCONNECTED.value:
            if my_ch341.connect_event_vrx() == 1:
                my_ch341.status = ch341_status.EVENT_VRX_CONNECTED.value
            else:
                time.sleep(0.2)

        elif my_ch341.status == ch341_status.EVENT_VRX_UPDATE.value:
            try:
                with open(my_ch341.fw_path, "rb") as fw_file:
                    file_size = os.path.getsize(my_ch341.fw_path)
                    head_size = fw_file.read(8)
                try:
                    file5680_size = int(head_size) - 2560
                except (TypeError, ValueError):
                    file5680_size = 65536

                if file_size <= 0 or file_size > 10000000 or file5680_size < 0 or file5680_size >= 65536:
                    raise ValueError("Invalid Event VRX firmware image")

                # The connection is established before download and retained
                # until this point. Re-open defensively if the handle was
                # released while the download was in progress.
                if my_ch341.dll_object.open_device() < 0:
                    raise RuntimeError("Unable to open CH34x device for Event VRX flash")
                my_ch341.write_event_vrx_fw_to_flash(my_ch341.fw_path)
                my_ch341.status = ch341_status.EVENT_VRX_UPDATEDONE.value
            except Exception as exc:
                print(f"Event VRX flash failed: {exc}")
                my_ch341.status = ch341_status.EVENT_VRX_FW_ERROR.value
            finally:
                if getattr(my_ch341.dll_object, "is_open", False):
                    try:
                        my_ch341.flash_release()
                    except Exception as exc:
                        print(f"Event VRX flash release failed: {exc}")
                my_ch341.dll_object.close_device()

        # ---------------------- Radio ------------------------------------
        elif my_ch341.status == ch341_status.RADIO_DISCONNECTED.value:
            try:
                # 1 = an HDZero Radio answered ATPING; 2 = another STM32
                # serial device was found but did not identify as HDZero.
                if my_radio.radio_is_active() == 1:
                    my_ch341.status = ch341_status.RADIO_CONNECTED.value
                else:
                    time.sleep(0.2)
            except Exception as exc:
                print(f"Radio detection failed: {exc}")
                my_radio.close()
                time.sleep(0.2)

        elif my_ch341.status == ch341_status.RADIO_UPDATE_ELRS_TX.value:
            try:
                if my_ch341.parse_radio_fw(my_ch341.fw_path) == 0:
                    my_ch341.status = ch341_status.RADIO_FW_ERROR.value
                else:
                    my_ch341.fw_index = 1
                    my_ch341.update_error_flag = 0
                    if not my_radio.program_elrs_tx():
                        my_ch341.update_error_flag = 1
                        print("Radio ELRS TX firmware update failed")
                    my_ch341.status = ch341_status.RADIO_UPDATE_ELRS_BACKPACK.value
            except Exception as exc:
                print(f"Radio ELRS TX update failed: {exc}")
                my_radio.close()
                my_ch341.update_error_flag = 1
                my_ch341.status = ch341_status.RADIO_UPDATE_ELRS_BACKPACK.value

        elif my_ch341.status == ch341_status.RADIO_UPDATE_ELRS_BACKPACK.value:
            my_ch341.written_len = 400
            my_ch341.fw_index = 2
            try:
                if not my_radio.program_elrs_backpack():
                    my_ch341.update_error_flag += 2
                    print("Radio ELRS Backpack firmware update failed")
            except Exception as exc:
                print(f"Radio ELRS Backpack update failed: {exc}")
                my_radio.close()
                my_ch341.update_error_flag += 2
            my_ch341.status = ch341_status.RADIO_UPDATE_STM32.value

        elif my_ch341.status == ch341_status.RADIO_UPDATE_STM32.value:
            my_ch341.written_len = 800
            my_ch341.fw_index = 3
            try:
                stm32_ok = my_radio.program_stm32()
            except Exception as exc:
                print(f"Radio STM32 update failed: {exc}")
                my_radio.close()
                stm32_ok = False

            if not stm32_ok:
                my_ch341.status = ch341_status.RADIO_UPDATE_STM32_FAILED.value
            elif my_ch341.update_error_flag:
                my_ch341.status = ch341_status.RADIO_UPDATE_ELRS_FAILED.value
            else:
                my_ch341.status = ch341_status.RADIO_UPDATE_DONE.value
        # ---------------------- Radio ------------------------------------
        elif my_ch341.status == ch341_status.RADIO_DISCONNECTED.value:  # connect radio
            if my_radio.radio_is_active() != 0:
                my_ch341.status = ch341_status.RADIO_CONNECTED.value
        elif my_ch341.status == ch341_status.RADIO_UPDATE_ELRS_TX.value:  # update elrs tx
            if my_ch341.parse_radio_fw(my_ch341.fw_path) == 0:
                my_ch341.status = ch341_status.RADIO_FW_ERROR.value

            my_ch341.fw_index = 1
            my_ch341.update_error_flag = 0

            if my_radio.program_elrs_tx() == False:
                my_ch341.update_error_flag = 1
            my_ch341.status = ch341_status.RADIO_UPDATE_ELRS_BACKPACK.value

        elif my_ch341.status == ch341_status.RADIO_UPDATE_ELRS_BACKPACK.value:  # update elrs backpack
            my_ch341.written_len = 400
            my_ch341.fw_index = 2

            if my_radio.program_elrs_backpack() == False:
                my_ch341.update_error_flag += 2
            my_ch341.status = ch341_status.RADIO_UPDATE_STM32.value

        elif my_ch341.status == ch341_status.RADIO_UPDATE_STM32.value:  # update elrs backpack
            my_ch341.written_len = 800
            my_ch341.fw_index = 3
            if my_radio.program_stm32() == False:
                my_ch341.status = ch341_status.RADIO_UPDATE_STM32_FAILED.value
            elif my_ch341.update_error_flag:
                my_ch341.status = ch341_status.RADIO_UPDATE_ELRS_FAILED.value
            else:
                my_ch341.status = ch341_status.RADIO_UPDATE_DONE.value

        else:
            time.sleep(0.1)
