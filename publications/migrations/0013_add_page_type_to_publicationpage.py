from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("publications", "0012_alter_collection_colophon_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="publicationpage",
            name="page_type",
            field=models.CharField(
                choices=[
                    ("publication", "Publication"),
                    ("data", "Data"),
                    ("source", "Source"),
                    ("other", "Other"),
                ],
                default="other",
                max_length=255,
                verbose_name="Type of page",
            ),
        ),
    ]
