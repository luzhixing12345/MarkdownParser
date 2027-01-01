import MarkdownParser
import unittest
import os


class TestMyMdParser(unittest.TestCase):
    def test_code_group(self):
        md = """::: code-group

```bash [Linux]
sudo apt install git
```

```bash [macOS]
brew install git
```

```powershell [Windows]
winget install --id Git.Git
```

:::
after"""
        self.assertEqual(
            MarkdownParser.parse(md),
            "<div class='markdown-body'><div class=\"code-group\">"
            '<details open><summary>Linux</summary><pre class="language-bash"><code>sudo apt install git</code></pre></details>'
            '<details><summary>macOS</summary><pre class="language-bash"><code>brew install git</code></pre></details>'
            '<details><summary>Windows</summary><pre class="language-powershell"><code>winget install --id Git.Git</code></pre></details>'
            '</div><p>after</p></div>',
        )

    def test_code_group_labels_and_literal_marker(self):
        md = '::: code-group\n```py{1} [A & B]\n:::\n```\n```js\na < b\n```\n:::'
        output = MarkdownParser.parse(md)
        self.assertIn('<summary>A &amp; B</summary><pre class="language-py"><code>:::</code>', output)
        self.assertIn('<summary>js</summary><pre class="language-js"><code>a &lt; b</code>', output)

    def test_invalid_code_group(self):
        for suffix in ("", "\nmore text\n:::", "\n\nmore text"):
            output = MarkdownParser.parse("::: code-group\n```py\nx\n```" + suffix)
            self.assertIn("<p>::: code-group</p>", output)
            self.assertIn('<pre class="language-py"><code>x</code></pre>', output)

    def test_parse_heading(self):
        self.maxDiff = None
        
        test_nums = len(os.listdir("./testfiles/md"))
        
        md_root_path = f"./testfiles/md"
        html_root_path = f"./testfiles/html"
        MarkdownParser.parse("")
        MarkdownParser.parse("# Heading")
        MarkdownParser.parse("", toc=True)

        failed_test_ids = []

        for i in range(1, test_nums + 1):
            md_path = os.path.join(md_root_path, f"test{i}.md")
            html_path = os.path.join(html_root_path, f"test{i}.html")
            MarkdownParser.parse_file(md_path)
            html = MarkdownParser.parse_file(md_path, toc=True)

            # with open(html_path, "w", encoding="utf-8") as f:
            #     f.write(html)

            with open(html_path, "r", encoding="utf-8") as f:
                md_result = f.read()
                if md_result != html: # pragma: no cover
                    print(f"\033[31mtest {i} failed\033[0m")
                    failed_test_ids.append(i)
                else:
                    print(f"\033[32mtest {i} passed\033[0m")

        if len(failed_test_ids) > 0: # pragma: no cover
            print(f"failed test ids: {failed_test_ids}")
            self.assertTrue(False)

        print("all tests passed!")


if __name__ == "__main__": # pragma: no cover
    unittest.main()
