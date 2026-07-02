import arvestapi.peertube
from utils import read_login

VIDEO_FILE = "/Users/jacob/Documents/Repos/ARVEST-APP/arvest-playground-server/tmp/54e5c3a1-fcfb-4a61-a0b1-8e72d4e1d0d0..mp4"
# USERNAME, PASSWORD = read_login("examples/login/test-pt.txt")

pt = arvestapi.peertube.Peertube("jdchart", "Halib0barvest1")

# vids = pt.get_videos()

# for item in vids:
#     print(item.url)
# print()

created = pt.add_video(VIDEO_FILE, name = "Test upload", tags = ["tag 1", "tag2"])
print(created.url)