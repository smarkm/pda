// 没指定证书时固定用本机签名（-）。electron-builder 按「名字里含有 -」去找，可能误选到钥匙串里别的证书
const { signAsync } = require('@electron/osx-sign');
exports.default = o => signAsync({ ...o, identity: process.env.PDA_SIGN ? o.identity : '-' });
