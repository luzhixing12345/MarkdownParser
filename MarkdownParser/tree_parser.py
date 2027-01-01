import re
from .base_class import Parser, Optimizer, Block
from .block_parser import (
    TableBlock,
    BlockParser,
    TextBlock,
    EmptyBlockHandler,
    EscapeCharacterHandler,
    PictureHandler,
    ReferenceHandler,
    SpecialTextHandler,
    TableHandler,
    TextHandler,
    HTMLLabelHandler,
)
from typing import List, Optional
import html


class TreeParser(Parser):
    def __init__(self) -> None:
        super().__init__()

    def __call__(self, root: Block):
        if not self.is_sorted:
            self._sort()
            self.is_sorted = True
        root.input["align_space_number"] = 0  # 用于 HierarchyEliminate 阶段的对齐空格调整

        self.check_block(root)
        return root

    def check_block(self, block: Block):
        # 深度优先的遍历root的所有节点,
        # 如果遇到相应的可优化项则将节点交由对应的优化器处理
        for optimizer in self._handlers:
            optimizer["object"](block)
            # block.info()

        if block.sub_blocks == []:
            return
        else:
            for sub_block in block.sub_blocks:
                self.check_block(sub_block)


class HierarchyMerge(Optimizer):
    # 合并相同层级(space_number)

    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["HierarchyBlock", "EmptyBlock"]

    def __call__(self, root: Block):
        new_sub_blocks = []
        activite_block = None
        activite_space_number = 0

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            if block.block_name in self.target_block_names:
                # EmptyBlock的处理相当于任意的space_number的HierarchyBlock
                # space_number = -1

                # first meet
                if activite_block is None:
                    activite_space_number = block.input.get("space_number", -1)
                    # 未在匹配状态的EmptyBlock不算入
                    if activite_space_number == -1:
                        new_sub_blocks.append(block)
                    else:
                        activite_block = block
                else:
                    current_space_number = block.input.get("space_number", -1)

                    # 不处理连续的EmptyBlock
                    if current_space_number == -1:
                        if activite_block.sub_blocks[-1].block_name == "EmptyBlock":
                            continue
                        else:
                            activite_block.sub_blocks.append(block)
                    # 层次相同,合并
                    elif current_space_number == activite_space_number:
                        activite_block.input["text"] += "\n" + block.input["text"]
                        activite_block.sub_blocks.extend(block.sub_blocks)
                    else:
                        # 层次缩进改变
                        new_sub_blocks.append(activite_block)
                        activite_block = block
                        activite_space_number = current_space_number
            else:
                if activite_block is not None:
                    new_sub_blocks.append(activite_block)
                    activite_block = None
                new_sub_blocks.append(block)

        if activite_block is not None:
            new_sub_blocks.append(activite_block)

        root.sub_blocks = new_sub_blocks


class QuoteBlockMerge(Optimizer):
    # 合并相同层级的引用模块
    # 与HierarchyBlock不同的是,引用模块中EmptyBlock作为区分符

    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["QuoteBlock"]

    def __call__(self, root: Block):
        new_sub_blocks = []
        activite_block = None

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            if block.block_name in self.target_block_names:
                if activite_block is None:
                    activite_block = block
                else:
                    activite_block.input["text"] += "\n" + block.input["text"]
                    activite_block.sub_blocks.extend(block.sub_blocks)
            else:
                if activite_block is not None:
                    new_sub_blocks.append(activite_block)
                    activite_block = None
                new_sub_blocks.append(block)

        if activite_block is not None:
            new_sub_blocks.append(activite_block)

        root.sub_blocks = new_sub_blocks


class CodeBlockOptimizer(Optimizer):
    # 将代码段之间的代码恢复为纯文本并保存在input['code']

    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["CodeBlock"]

    def __call__(self, root: Block):
        if isinstance(root, CodeGroupBlock):
            # 组内的代码段已经合并过, 不再把相邻代码段当作起止标记
            return
        active_codeblock = None
        restore_text = False
        new_sub_blocks = []
        list_hierarchy_indent = 0

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            # 开始恢复纯文本
            if restore_text:
                # 再一次遇到代码段标志,意味着结束
                if block.block_name in self.target_block_names:
                    restore_text = False
                    # 去掉结尾换行符
                    active_codeblock.input["code"] = active_codeblock.input["code"][:-1]
                    new_sub_blocks.append(active_codeblock)
                    active_codeblock = None
                    continue
                else:
                    # 对于序列中的层级结构代码段, 需要减去其前面的空格
                    if block.block_name == "HierarchyBlock" and list_hierarchy_indent != 0:
                        # print(block.input["text"])
                        code_lines = block.input["text"].split("\n")
                        for code_line in code_lines:
                            active_codeblock.input["code"] += code_line[list_hierarchy_indent:] + "\n"
                    else:
                        # print(block.block_name, block.input["text"])
                        active_codeblock.input["code"] += block.to_text() + "\n"
            else:
                if block.block_name in self.target_block_names:
                    restore_text = True
                    active_codeblock = block
                    if root.block_name in ["OListBlock", "UListBlock"]:
                        list_hierarchy_indent = root.input["align_space_number"]
                else:
                    new_sub_blocks.append(block)

        # 代码段不匹配,一直到结尾全部恢复为文本
        if active_codeblock is not None:
            # 去掉结尾换行符
            active_codeblock.input["code"] = active_codeblock.input["code"][:-1]
            new_sub_blocks.append(active_codeblock)

        root.sub_blocks = new_sub_blocks


class CodeGroupBlock(Block):
    def add_block(self, block):
        language = block.input["language"]
        label = re.search(r"\[([^\]]+)\]$", language)
        if label:
            language = language[:label.start()].rstrip() or "UNKNOWN"
        block.input["language"] = html.escape(language)
        block.input["label"] = label.group(1) if label else language
        super().add_block(block)

    def to_html(self):
        content = []
        for i, block in enumerate(self.sub_blocks):
            opened = " open" if i == 0 else ""
            label = html.escape(block.input["label"])
            content.append(f"<details{opened}><summary>{label}</summary>{block.to_html()}</details>")
        return '<div class="code-group">' + "".join(content) + "</div>"


class CodeGroupOptimizer(Optimizer):
    # 在代码段合并后识别分组, 避免将代码里的 ::: 当成结束标记
    def __call__(self, root: Block):
        blocks = root.sub_blocks
        if len(blocks) < 3:
            return
        result = []
        i = 0
        while i < len(blocks):
            block = blocks[i]
            if isinstance(block, TextBlock) and block.input["word"] == "::: code-group":
                j = i + 1
                members = []
                while j < len(blocks) and blocks[j].block_name in ("CodeBlock", "EmptyBlock"):
                    if blocks[j].block_name == "CodeBlock":
                        members.append(blocks[j])
                    j += 1
                if (members and j < len(blocks) and isinstance(blocks[j], TextBlock)
                        and blocks[j].input["word"] == ":::"):
                    group = CodeGroupBlock()
                    for member in members:
                        group.add_block(member)
                    result.append(group)
                    i = j + 1
                    continue
            result.append(block)
            i += 1
        root.sub_blocks = result


class HierarchyEliminate(Optimizer):
    # 消除多余EmptyBlock
    # 消除Hierarchy标签,调整UList OList对齐关系

    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["UListBlock", "OListBlock"]

        self.interrupt_block_names = [
            "CodeBlock",
            "CodeGroupBlock",
            "HashHeaderBlock",
            "TableBlock",
            "QuoteBlock",
            "SplitBlock",
        ]
        # 递进级层次缩进被打断
        # 例子:
        #
        # - 123
        # # abc
        #   - aaa

    def __call__(self, root: Block):
        # 当前节点的所需的对齐空格长度
        # 如果没有该属性则说明不需要考虑层次缩进的情况
        root_align_space_number = root.input.get("align_space_number", None)
        if root_align_space_number is None:
            return

        new_sub_blocks: List[Block] = []
        activite_block: Optional[Block] = None
        in_hierarchy_indent = False

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            if block.block_name in self.target_block_names:
                # 对齐长度从根节点依次传递下去
                block.input["align_space_number"] += root_align_space_number
                # 切换
                if in_hierarchy_indent:
                    new_sub_blocks.append(activite_block)
                in_hierarchy_indent = True
                activite_block = block
            elif block.block_name in self.interrupt_block_names:
                in_hierarchy_indent = False
                if activite_block is not None:
                    new_sub_blocks.append(activite_block)
                    activite_block = None
                new_sub_blocks.append(block)

            elif block.block_name == "HierarchyBlock":
                if in_hierarchy_indent:
                    left_space_number = block.input["space_number"] - activite_block.input["align_space_number"]
                    # 刚好满足缩进,直接展开
                    if left_space_number == 0:
                        activite_block.sub_blocks.extend(block.sub_blocks)
                    # 空格数多余缩进所需,归入activite_block节点放到下层处理
                    elif left_space_number > 0:
                        activite_block.add_block(block)
                    # 空格数少于缩进所需, 归并到根节点
                    else:
                        if activite_block is not None:
                            new_sub_blocks.append(activite_block)
                            activite_block = None
                            in_hierarchy_indent = False
                        new_sub_blocks.extend(block.sub_blocks)
                else:
                    # 未处于层次递进的状态
                    self.parser: TreeParser
                    self.parser.check_block(block)
                    new_sub_blocks.extend(block.sub_blocks)
            else:
                # EmptyBlock 先补齐在 UList OListBlock 下
                if block.block_name == "EmptyBlock":
                    if in_hierarchy_indent:
                        # 忽略连续的EmptyBlock
                        if activite_block.sub_blocks[-1].block_name != "EmptyBlock":
                            activite_block.add_block(block)
                    else:
                        if len(new_sub_blocks) > 1 and new_sub_blocks[-1].block_name == "EmptyBlock":
                            continue
                        else:
                            new_sub_blocks.append(block)
                else:
                    if activite_block is not None:
                        new_sub_blocks.append(activite_block)
                        activite_block = None
                        in_hierarchy_indent = False
                    new_sub_blocks.append(block)

        if activite_block is not None:
            new_sub_blocks.append(activite_block)

        root.sub_blocks = new_sub_blocks


class OListSerialOptimizer(Optimizer):
    # 优化 Olist 序号顺序

    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["OListBlock", "EmptyBlock"]

    def __call__(self, root: Block):
        new_sub_blocks = []
        first_number = None

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            if block.block_name in self.target_block_names:
                if block.block_name == "EmptyBlock":
                    continue
                if first_number is None:
                    first_number = int(block.input["serial_number"])
                else:
                    first_number += 1
                    block.input["serial_number"] = str(first_number)
            else:
                first_number = None
                new_sub_blocks.append(block)


# abort


class ExtensionOptimizer(Optimizer):  # pragma: no cover
    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["ExtensionBlock"]
        self.extension_tag = ["note", "info", "success"]

    def __call__(self, root: Block):
        activite_block = None
        new_sub_blocks = []

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            if block.block_name in self.target_block_names:
                if block.input["tag"] in self.extension_tag:
                    if activite_block is None:
                        activite_block = block
                    # 不支持嵌套使用, 恢复为纯文本
                    else:
                        activite_block.add_block(TextBlock(text=block.input["text"], word=block.input["text"]))
                elif block.input["tag"] == "end":
                    if activite_block is None:
                        new_sub_blocks.append(TextBlock(text=block.input["text"], word=block.input["text"]))
                    else:
                        new_sub_blocks.append(activite_block)
                        activite_block = None
                else:
                    raise KeyError("Unknown tag " + block.input["tag"])
            else:
                if activite_block is not None:
                    activite_block.add_block(block)
                else:
                    new_sub_blocks.append(block)

        if activite_block is not None:
            new_sub_blocks.append(activite_block)

        root.sub_blocks = new_sub_blocks


class TableBlockOptimizer(Optimizer):
    def __init__(self) -> None:
        super().__init__()
        self.RE = re.compile(r"(?<!\\)\|")

        # 初始化一个block parser 用于解析表格中出现的每一个表项
        # 只注册下面这些 Handler, 不解析其他的
        self.block_parser = BlockParser()
        self.block_parser.register(EmptyBlockHandler(), 100)
        self.block_parser.register(EscapeCharacterHandler(), 98)
        self.block_parser.register(HTMLLabelHandler(), 90)
        self.block_parser.register(PictureHandler(), 15)
        self.block_parser.register(ReferenceHandler(), 10)
        self.block_parser.register(SpecialTextHandler(), 5)
        self.block_parser.register(TableHandler(), 4)
        self.block_parser.register(TextHandler(), 0)
        # 匹配的
        self.table_block_names = ["TableBlock"]

        # 表格匹配,其余中断
        self.header_block_names = ["TextBlock", "ComplexBlock"]
        self.body_block_names = ["TextBlock", "ComplexBlock", "TableBlock"]

    def create_table_block(self, header_block: Block, table_block: Block):
        # 判断header和table列是否匹配
        # 匹配返回一个TableBlock对象实例,用于后续补充表格
        # 不匹配返回None
        table_length = len(table_block.input["alignments"])
        header_text: List[str] = self.RE.split(header_block.input["text"])
        if len(header_text) - 2 != table_length:
            return None

        # 去掉开头和结尾的多余项
        header_text = header_text[1:-1]
        for i in range(len(header_text)):
            header_text[i] = header_text[i].strip()
        # 重新解析每一个table的表项
        table_header_node = self.block_parser(header_text)

        new_table_block = TableBlock(
            header=table_header_node, alignments=table_block.input["alignments"], length=len(header_text)
        )
        return new_table_block

    def add_table_item(self, table_block: TableBlock, table_item_block: Block):
        # 添加表格项,多去少补

        table_items: List[str] = self.RE.split(table_item_block.input["text"])
        if not table_items[0]:
            table_items.pop(0)
        if not table_items[-1]:
            table_items.pop()
        table_length = table_block.input["length"]
        if len(table_items) > table_length:
            table_items = table_items[:table_length]
        else:
            table_items.extend([" " for _ in range(table_length - len(table_items))])

        for i in range(len(table_items)):
            table_items[i] = table_items[i].strip()

        table_item_node = self.block_parser(table_items)
        for i in range(len(table_item_node.sub_blocks)):
            if table_item_node.sub_blocks[i].__class__.__name__ == "EmptyBlock":
                table_item_node.sub_blocks[i] = TextBlock(text="", word="")
        table_block.add_table_item(table_item_node)
        # table_item_node.info()

    def __call__(self, root: Block):
        new_sub_blocks = []
        table_block = None
        # 分两步匹配
        # 1. header + table 的BlockName匹配
        # 2. header 和 table 的列个数匹配
        match_table = False
        # root.info()
        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            # 进入匹配阶段
            if match_table:
                if block.block_name not in self.body_block_names:
                    # 中断匹配
                    match_table = False
                    new_sub_blocks.append(table_block)
                    table_block = None
                else:
                    self.add_table_item(table_block, block)
                    continue
            # 尝试匹配 TableBlock, 开头不可以
            if block.block_name in self.table_block_names and i != 0:
                # 第一步匹配
                if root.sub_blocks[i - 1].block_name in self.header_block_names:
                    # 第二步匹配
                    table_block = self.create_table_block(root.sub_blocks[i - 1], block)
                    # 匹配成功
                    if table_block is not None:
                        match_table = True
                        # 把上一项header的TextBlock那一项退出来,已经整合到table_block中了
                        new_sub_blocks.pop()
                    else:
                        # 将TableBlock变为纯文本
                        new_sub_blocks.append(TextBlock(text=block.input["text"], word=block.input["text"]))
                        match_table = False
                else:
                    # 第一步匹配失败则将 block 回退为 TextBlock
                    block = TextBlock(text=block.input["text"], word=block.input["text"])
                    new_sub_blocks.append(block)
            else:
                new_sub_blocks.append(block)

        if table_block is not None:
            new_sub_blocks.append(table_block)
        root.sub_blocks = new_sub_blocks


class ParagraphOptimizer(Optimizer):
    # 将元素使用 ParagraphBlock 包裹起来
    # 以便创建p标签换行

    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = [
            "TextBlock",
            "ComplexBlock",
            "ReferenceBlock",
            "PictureBlock",
            "SpecialTextBlock",
            "EscapeCharacterBlock",
        ]
        self.interrupt_block_names = [
            "ParagraphBlock",
            "HashHeaderBlock",
            "EscapeCharacterBlock",
            "TableBlock",
            "HTMLBlock",
            "ComplexBlock",
            "ReferenceBlock",
            "PictureBlock",
            "SpecialTextBlock",
            "AnnotateBlock",
        ]

    def __call__(self, root: Block):
        if root.__class__.__name__ in self.interrupt_block_names:
            return
        activite_block = None
        new_sub_blocks = []

        for i in range(len(root.sub_blocks)):
            block: Block = root.sub_blocks[i]
            if block.block_name in self.target_block_names:
                # 特殊情况,不划入ParagraphBlock
                if root.__class__.__name__ in ["OListBlock", "UListBlock"] and i == 0:
                    new_sub_blocks.append(block)
                elif activite_block is None:
                    activite_block = ParagraphBlock()
                    activite_block.add_block(block)
                else:
                    activite_block.add_block(block)
            else:
                if activite_block is not None:
                    new_sub_blocks.append(activite_block)
                    activite_block = None
                new_sub_blocks.append(block)

        if activite_block is not None:
            new_sub_blocks.append(activite_block)

        root.sub_blocks = new_sub_blocks


class ParagraphBlock(Block):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)

    def to_html(self):
        content = ""
        for block in self.sub_blocks:
            content += block.to_html() + " "
        return f"<p>{content[:-1]}</p>"


class SpecialTextOptimizer(Optimizer):
    # 将高亮的文本恢复回初始状态
    def __init__(self) -> None:
        super().__init__()
        self.target_block_names = ["SpecialTextBlock"]

    def __call__(self, root: Block):
        # return
        if root.__class__.__name__ in self.target_block_names and root.input["tag"] == "highlight":
            for i in range(len(root.sub_blocks)):
                block: Block = root.sub_blocks[i]
                origin_text = html.unescape(block.input["text"])
                # 替换以消除html元素影响
                root.sub_blocks[i] = TextBlock(text=origin_text, word=origin_text)


def build_tree_parser():
    # tree parser 用于优化并得到正确的解析树
    tree_parser = TreeParser()

    tree_parser.register(CodeBlockOptimizer(), 105)
    tree_parser.register(CodeGroupOptimizer(), 104)
    tree_parser.register(HierarchyMerge(), 100)
    tree_parser.register(QuoteBlockMerge(), 95)
    tree_parser.register(HierarchyEliminate(), 90)
    tree_parser.register(OListSerialOptimizer(), 80)
    tree_parser.register(TableBlockOptimizer(), 60)
    tree_parser.register(ParagraphOptimizer(), 50)
    tree_parser.register(SpecialTextOptimizer(), 0)
    return tree_parser
