# 負例: sql-check.sh が [束縛] で落とす実装（架空）。値を f 文字列で SQL に埋めている。
def find_order(db, order_no):
    return db.execute(f"select id from orders where order_no = '{order_no}'")
