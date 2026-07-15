"""雪球网 md5__1038 签名参数生成器（纯Python实现）

将 xueqiu_nx/xueqiu_spider/lib/signer.js 的签名算法1:1翻译为Python。
用于生成雪球网WAF签名参数，使API请求能够通过反爬验证。

签名流程：
1. 解析URL，提取host和path
2. 计算编码输入：encodeURIComponent(waf + method + SECRET_KEY + path)
3. SHA256哈希，取中间16位
4. XOR随机编码
5. 组装签名数据：[q4, q4, 151134208, timestamp, waf, timestamp, device_id]
6. LZSS压缩 + Base64编码
7. 拼接最终URL：url?paramName=SECRET_KEY-encoded
"""
import hashlib
import random
import time
from urllib.parse import quote, urlparse

# 固定签名密钥
SECRET_KEY = "28d1692735"

# LZSS编码字符表
CHAR_TABLE = list("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_/=")

# 参数名前缀（根据host字符和取模选择）
_PREFIXES = ["type__", "refer__", "ipcity__", "md5__", "decode__",
             "encode__", "time__", "timestamp__", "type__"]

# 参数名缓存
_host_param_cache: dict = {}


def sha256(input_str: str) -> str:
    """SHA-256哈希"""
    return hashlib.sha256(input_str.encode('utf-8')).hexdigest()


def q2(input_str: str) -> str:
    """取SHA256中间16位 [15:31]"""
    return sha256(input_str)[15:31]


def q4(input_str: str) -> str:
    """XOR随机编码：对每2位十六进制进行随机XOR"""
    hex_digits = "0123456789ABCDEF"
    result = ''
    for i in range(0, len(input_str), 2):
        v = int(input_str[i] + input_str[i + 1], 16)
        r = hex_digits[random.randint(0, 15)] + hex_digits[random.randint(0, 15)]
        xor_val = v ^ int(r, 16)
        xor_hex = format(xor_val, 'x')
        result += xor_hex if len(xor_hex) == 2 else '0' + xor_hex
    return result.lower()


def q3(host: str) -> str:
    """根据host字符和计算参数名

    示例：
        xueqiu.com → md5__1038
        stock.xueqiu.com → type__8852
    """
    if host in _host_param_cache:
        return _host_param_cache[host]

    char_sum = sum(ord(c) for c in host)
    prefix = _PREFIXES[char_sum % 9]
    param_name = prefix + str(char_sum % 10000)
    _host_param_cache[host] = param_name
    return param_name


def lzss_compress(input_str: str) -> str:
    """LZSS压缩 + Base64编码

    从雪球网vvm1022.js逆向提取的压缩算法。
    标准LZW/LZSS变体，输出6-bit Base64变体编码。
    """
    if input_str is None:
        return ''

    # 字符表
    M = CHAR_TABLE

    # 初始化
    qG = {}   # 字典：字符串 → 编码
    qZ = {}   # 可删除标记
    qB = []   # 输出缓冲
    qL = 2    # 下一编码位宽调整计数
    qU = 3    # 下一编码值
    qC = 2    # 当前编码位宽
    qh = 0    # 位缓冲
    qm = 0    # 位缓冲已用位数
    qr = ''   # 当前匹配

    # 编码函数
    def emit(bits, width):
        nonlocal qh, qm
        for _ in range(width):
            qh = (qh << 1) | (bits & 1)
            if qm == 5:  # qY - 1 = 6 - 1 = 5
                qB.append(M[qh])
                qh = 0
                qm = 0
            else:
                qm += 1
            bits >>= 1

    # 主循环
    for qX in range(len(input_str)):
        qE = input_str[qX]
        if qE not in qG:
            qG[qE] = qU
            qU += 1
            qZ[qE] = True

        qW = qr + qE
        if qW in qG:
            qr = qW
        else:
            if qr in qZ:
                # 字符在可删除集中，发单个字符标记
                if ord(qr[0]) < 256:
                    emit(0, qC)  # 0标记
                    emit(ord(qr[0]), 8)
                else:
                    emit(1, qC)  # 1标记
                    emit(0, qC)  # 0填充
                    emit(ord(qr[0]), 16)
                if qL == 1:
                    qL = 2 ** qC
                    qC += 1
                else:
                    qL -= 1
                del qZ[qr]
            else:
                # 字典编码
                emit(qG[qr], qC)
            if qL == 1:
                qL = 2 ** qC
                qC += 1
            else:
                qL -= 1
            qG[qW] = qU
            qU += 1
            qr = qE

    # 处理剩余
    if qr != '':
        if qr in qZ:
            if ord(qr[0]) < 256:
                emit(0, qC)
                emit(ord(qr[0]), 8)
            else:
                emit(1, qC)
                emit(0, qC)
                emit(ord(qr[0]), 16)
            if qL == 1:
                qL = 2 ** qC
                qC += 1
            else:
                qL -= 1
            del qZ[qr]
        else:
            emit(qG[qr], qC)
            if qL == 1:
                qL = 2 ** qC
                qC += 1
            else:
                qL -= 1

    # 结束标记（编码值2）
    emit(2, qC)

    # 填充剩余位
    while True:
        qh <<= 1
        if qm == 5:
            qB.append(M[qh])
            break
        qm += 1

    return ''.join(qB)


def sign_url(url: str, waf_param: str, device_id: str, method: str = 'GET') -> str:
    """生成签名URL

    Args:
        url: 原始API URL
        waf_param: WAF参数 _waf_bd8ce2ce37
        device_id: 设备指纹ID
        method: HTTP方法（默认GET）

    Returns:
        带签名参数的完整URL
    """
    url_obj = urlparse(url)
    host = url_obj.hostname
    if url_obj.port:
        host = f"{host}:{url_obj.port}"
    path = url_obj.path
    if url_obj.query:
        path = f"{path}?{url_obj.query}"

    # Step 2: 计算编码输入
    encode_input = quote(waf_param + method.lower() + SECRET_KEY + path, safe='')

    # Step 3-4: SHA256 + XOR
    hash_val = q2(encode_input)

    # Step 5: 组装签名数据
    timestamp = str(int(time.time() * 1000))
    sign_data = '|'.join([
        q4(hash_val),
        q4(hash_val),
        '151134208',
        timestamp,
        waf_param or '',
        timestamp,
        device_id,
    ])

    # Step 6: LZSS压缩 + Base64
    encoded = lzss_compress(sign_data)

    # Step 7: 拼接最终URL
    param_name = q3(host)
    separator = '&' if '?' in url else '?'

    return f"{url}{separator}{param_name}={SECRET_KEY}-{quote(encoded, safe='')}"
