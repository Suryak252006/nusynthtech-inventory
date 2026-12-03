from database_reports import export_level2


if __name__ == "__main__":
    for report in export_level2():
        print("Exported {}".format(report))
