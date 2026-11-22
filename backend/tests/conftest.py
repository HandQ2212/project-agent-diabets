"""Test không gọi LLM thật: DCIS_LLM=off → engine chạy luồng tất định (từ khoá). Test cần LLM dùng ScriptedLLM."""
import os

os.environ['DCIS_LLM'] = 'off'
