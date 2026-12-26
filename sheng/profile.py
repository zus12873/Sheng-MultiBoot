"""Public sheng OS3.0.303.0 LUN0 fields from SharkyWoA-sheng. See NOTICE.md."""

# Name, type GUID (little endian), first LBA, last LBA, attributes.
# The simulator creates the disk GUID and every unique partition GUID.
FIXED = (
    ("switch", "f7fe4a6a3f0d3a458a486373f67ffff0", 6, 7, 0x0),
    ("ssd", "42e7862c5e74dd4fbfd8b6a7ac638772", 8, 15, 0x0),
    ("dbg", "3bb6007b10db444ab54414d344f55dac", 16, 23, 0x0),
    ("bk01", "9010cc60f11f29439fba7aa104f27f2b", 24, 31, 0x0),
    ("bk02", "3096c6a2b18b8c4a9d9f38ab1d15c06c", 32, 63, 0x0),
    ("bk03", "deb8e553a6c66747875f6b72ecbed0b0", 64, 127, 0x0),
    ("bk04", "41bfae30dbc0614fb467c454efbe20c4", 128, 255, 0x0),
    ("keystore", "29407dde5b0fc841ae7ef6c023a02b33", 256, 383, 0x0),
    ("frp", "4d2db791e071bf4c9b8e236381cff17a", 384, 511, 0x0),
    ("countrycode", "4ea974aed5a7734a87c72a624e5c2733", 512, 1023, 0x0),
    ("misc", "1fc9ac827c35684a9c8f689e1b1a23a1", 1024, 2047, 0x0),
    ("bk05", "7d568a142fd9054eb2d0d425171c07db", 2048, 4095, 0x0),
    ("logfs", "eb3003bc10345149a61703898dbe3372", 4096, 6143, 0x0),
    ("ffu", "252b7e7c2cd52948ba6e76408df1b3cf", 6144, 8191, 0x0),
    ("devinfo", "f4dcad655c0c9a4dac2dd90b5cbfcd03", 8192, 12287, 0x1000000000000000),
    ("metadata", "c9988a9810292341aaec1cf6b1bc28f9", 12288, 28671, 0x0),
    ("mtdblk", "5e015d7655f0214fa74174914a7a924d", 28672, 36863, 0x0),
    ("blackbox", "37948e04113cd54ea9c12c3f42e1383a", 36864, 76287, 0x0),
    ("oops", "1f7549c5510a3443a85e7d3f4fdb3127", 76288, 80383, 0x0),
    ("rawdump", "23b3c966fcf7b648bf966f32e335a428", 80384, 157183, 0x0),
    ("bk010", "2fcae51842a68b4882d396e444258252", 157184, 163839, 0x1000000000000000),
    ("vbmeta_system_a", "9d8544136a3a144ca3169e696b3a5400", 163840, 163871, 0x1000000000000000),
    ("vbmeta_system_b", "53b83afe665b4a4dbf858d90af1c2c4a", 163872, 163903, 0x1000000000000000),
    ("mem", "ed8418427bc8424e8a93dba45eff4f5c", 163904, 164927, 0x1000000000000000),
    ("opconfig", "ceb49066e9701748b9f125d64d888357", 164928, 170047, 0x0),
    ("mbnconfig", "fca86ad9973be6d9144795a39ca79ec3", 170048, 178239, 0x0),
    ("rescue", "94c6945571c85f4b90b1690a6f68e0f7", 178240, 211007, 0x0),
    ("super", "e12da189415eb34c8b4cb1441eb5da38", 211008, 3094591, 0x0),
)

USERDATA_TYPE_HEX = "e6e7811b0df59b41a7392aeef8da3335"
ESP_TYPE_HEX = "28732ac11ff8d211ba4b00a0c93ec93b"
BASIC_TYPE_HEX = "a2a0d0ebe5b9334487c068b6b72699c7"
APPLE_APFS_TYPE_HEX = "ef57347c0000aa11aa1100306543ecac"
