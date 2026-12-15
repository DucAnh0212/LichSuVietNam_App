package com.example.vietnamhistoryapp.utils

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WikiLinkTextHelperTest {

    @Test
    fun testCleanWikiMarkdown_PreservesValidEventLinksAndRemovesGarbage() {
        val input = "Trong <a href=\"event://974\">Chiến dịch Ichi-Go</a> năm 1944, quân đội Nhật... <a href=\"event://384\">năm 1937</a>"
        val output = WikiLinkTextHelper.cleanWikiMarkdown(input)

        // Phải giữ nguyên vẹn đoạn văn bản và 2 thẻ <a> hợp lệ
        assertEquals("Trong <a href=\"event://974\">Chiến dịch Ichi-Go</a> năm 1944, quân đội Nhật... <a href=\"event://384\">năm 1937</a>", output)
    }

    @Test
    fun testCleanWikiMarkdown_RemovesDanglingGarbageLinkFragments() {
        val input = "Trong <a href=\"event://974\">Chiến dịch Ichi-Go</a> \"event://974\"> rác <a href=\"event://384\">năm 1937</a>"
        val output = WikiLinkTextHelper.cleanWikiMarkdown(input)

        // Mảnh rác "event://974"> phải bị loại bỏ hoàn toàn
        assertEquals("Trong <a href=\"event://974\">Chiến dịch Ichi-Go</a>  rác <a href=\"event://384\">năm 1937</a>", output)
    }

    @Test
    fun testCleanWikiMarkdown_MediaWikiHeaderConversion() {
        val input = "== Bối cảnh ==\nNăm 1945, tình hình thay đổi..."
        val output = WikiLinkTextHelper.cleanWikiMarkdown(input)

        // Chuyển == Bối cảnh == thành <b>Bối cảnh</b>
        assertTrue(output.contains("<b>Bối cảnh</b>"))
        assertFalse(output.contains("=="))
    }

    @Test
    fun testCleanWikiMarkdown_WikiBracketsRemoval() {
        val input = "Theo cuốn [[Khâm định Việt sử Thông giám cương mục]], vua Lê đã..."
        val output = WikiLinkTextHelper.cleanWikiMarkdown(input)

        // Bỏ ngoặc [[ ]], giữ lại tên
        assertEquals("Theo cuốn Khâm định Việt sử Thông giám cương mục, vua Lê đã...", output)
    }

    @Test
    fun testCleanWikiMarkdown_PreservesImageTags() {
        val input = "[[IMAGE:http://example.com/image.jpg|Trận đánh lịch sử]]"
        val output = WikiLinkTextHelper.cleanWikiMarkdown(input)

        // Giữ nguyên thẻ [[IMAGE:...]] để renderInlineImages sử dụng
        assertEquals("[[IMAGE:http://example.com/image.jpg|Trận đánh lịch sử]]", output)
    }

    @Test
    fun testCleanWikiMarkdown_DecodesHtmlEntities() {
        val input = "&quot;<a href=&quot;event://123&quot;&gt;Trận Bạch Đằng&lt;/a&gt;&quot;"
        val output = WikiLinkTextHelper.cleanWikiMarkdown(input)

        assertEquals("\"<a href=\"event://123\">Trận Bạch Đằng</a>\"", output)
    }
}
