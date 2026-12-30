"""示例脚本：财务数据汇总（用于演示 RPA执行器的流程登记、参数识别与执行）。

用法：
    python demo_finance.py --date 2026-12-29 --days 7 --mode fast --output report.txt [--verbose] [--fail]
"""

import argparse
import sys
import time


def main():
    parser = argparse.ArgumentParser(description="财务数据汇总示例")
    parser.add_argument("--date", default="今天", help="要处理的日期")
    parser.add_argument("--days", type=int, default=7, help="统计天数")
    parser.add_argument("--output", default="report.txt", help="输出文件路径")
    parser.add_argument("--mode", choices=["fast", "slow"], default="fast", help="处理模式")
    parser.add_argument("--verbose", action="store_true", help="输出详细日志")
    parser.add_argument("--fail", action="store_true", help="模拟执行失败")
    args = parser.parse_args()

    print(f"[INFO] 开始执行财务数据汇总：date={args.date} days={args.days} mode={args.mode}")
    if args.verbose:
        print("[DEBUG] 详细日志模式已开启")
        print("[DEBUG] 读取配置文件完成")
    time.sleep(0.4)
    for i in range(1, 4):
        print(f"[INFO] 正在处理第 {i} 批数据……")
        time.sleep(0.3)
    if args.fail:
        print("[ERROR] 模拟异常：数据源连接失败", file=sys.stderr)
        sys.exit(1)
    print(f"[INFO] 已生成输出文件：{args.output}")
    print("[INFO] 执行完成，退出码 0")


if __name__ == "__main__":
    main()