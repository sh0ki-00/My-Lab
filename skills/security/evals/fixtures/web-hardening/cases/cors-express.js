// 期待: FAIL CORS
// 負例: 受けた origin をそのまま許し、資格情報も許している。
const express = require('express');
const cors = require('cors');

const app = express();
app.use(cors({ origin: true, credentials: true }));
module.exports = { app };
