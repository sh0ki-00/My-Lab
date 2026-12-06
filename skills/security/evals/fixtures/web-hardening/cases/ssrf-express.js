// 期待: WARN SSRF
// 負例: 利用者の入力の URL を、許すホストの一覧と照らさずに取りに行く。
async function preview(req, res) {
  const target = req.query.url;
  const reply = await fetch(target);
  res.json({ status: reply.status });
}
module.exports = { preview };
