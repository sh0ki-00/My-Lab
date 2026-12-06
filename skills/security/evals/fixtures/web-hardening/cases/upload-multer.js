// 期待: WARN アップロード
// 負例: multer に大きさの上限も、種類の確かめも無い。
const multer = require('multer');

const upload = multer({ dest: 'uploads/' });
module.exports = { upload };
