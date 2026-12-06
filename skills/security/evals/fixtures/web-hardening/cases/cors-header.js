// 期待: FAIL CORS
// 負例: 受けた origin をヘッダーにそのまま返し、資格情報も許している。
function allowAll(req, res, next) {
  res.setHeader('Access-Control-Allow-Origin', req.headers.origin);
  res.setHeader('Access-Control-Allow-Credentials', 'true');
  next();
}
module.exports = { allowAll };
